"""Browser-bound Portal attempts and local FitCheck sessions."""

import base64
import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects.postgresql import insert

from ..contracts.resources import Preferences
from ..storage.preferences_repository import save_preferences
from ..integrations.anytoolai.client import PortalExpired, PortalPort, PortalRevoked, PortalUnavailable
from ..integrations.anytoolai.contracts import PortalScope
from ..metrics.identity_proof import VisitorContext
from ..metrics.lifecycle import append_domain_event, registration_key, verification_key
from ..storage.auth_repository import AuthRepository
from ..storage.database import unit_of_work
from ..storage.identity import AuthSession, Owner, User
from ..storage.portal_identity import PortalAttempt, PortalBrowser, PortalCredential, PortalPolicyFloor, PortalUser, prune_portal_storage
from .crypto import TOKEN_PATTERN, AuthCrypto, b64
from .errors import AuthError
from .portal_secrets import CredentialCipher
from .types import Clock, IssuedSession, Principal


@dataclass(frozen=True)
class LoginAttempt:
    state: str = field(repr=False)
    challenge: str
    binding_deadline: datetime


@dataclass(frozen=True)
class ConsumedAttempt:
    browser_digest: str = field(repr=False)
    generation: UUID
    verifier: str = field(repr=False)
    return_path: str
    expires_at: datetime
    visitor: VisitorContext | None = field(default=None, repr=False)


@dataclass(frozen=True)
class LocalOwner:
    user_id: UUID
    owner_id: UUID


def _scope_key(scope: PortalScope, user: UUID) -> dict:
    return dict(consumer_id=scope.consumer_id, tenant_id=scope.tenant_id, region=scope.region, portal_user_id=user)


class PortalSessions:
    def __init__(self, engine, crypto: AuthCrypto, cipher: CredentialCipher, clock: Clock, *, metrics_environment=None):
        self.engine = engine
        self.crypto = crypto
        self.cipher = cipher
        self.clock = clock
        self.metrics_environment = metrics_environment

    def begin(self, browser: str, return_path: str, visitor: VisitorContext | None = None) -> LoginAttempt:
        target = urlsplit(return_path)
        if (
            not return_path.startswith("/") or return_path.startswith("//")
            or target.scheme or target.netloc or "\\" in return_path
            or any(ord(char) < 32 or ord(char) == 127 for char in return_path)
        ):
            raise AuthError("invalid_token")
        digest = self._digest(browser)
        state, verifier = self.crypto.new_token(), self.crypto.new_token()
        state_digest = self.crypto.digest(state)
        payload = verifier
        if visitor is not None:
            payload = json.dumps({
                "verifier": verifier,
                "visitor_id": str(visitor.visitor_id),
                "cookie_issued_at": visitor.cookie_issued_at.isoformat(),
                "received_at": visitor.received_at.isoformat(),
                "request_id": str(visitor.request_id),
            })
        sealed = self.cipher.seal(payload, self._verifier_context(state_digest))
        now = self.clock()
        with unit_of_work(self.engine) as db:
            db.execute(insert(PortalBrowser).values(
                digest=digest, generation=uuid4(), retain_until=now + timedelta(days=1)
            ).on_conflict_do_nothing())
            binding = db.get(PortalBrowser, digest, with_for_update=True)
            binding.generation = uuid4()
            binding.retain_until = now + timedelta(days=1)
            db.add(PortalAttempt(
                state_digest=state_digest,
                browser_digest=digest,
                generation=binding.generation,
                verifier=f'{self.cipher.key_id}.{base64.urlsafe_b64encode(sealed).decode()}',
                return_path=return_path,
                expires_at=now + timedelta(minutes=10),
            ))
        return LoginAttempt(state, b64(hashlib.sha256(verifier.encode("ascii")).digest()), now + timedelta(days=1))

    def consume(self, browser: str, state: str) -> ConsumedAttempt:
        browser_digest, state_digest = self._digest(browser), self._digest(state)
        with unit_of_work(self.engine) as db:
            binding = db.get(PortalBrowser, browser_digest, with_for_update=True)
            if binding is None:
                raise AuthError("invalid_token")
            attempt = db.scalar(delete(PortalAttempt).where(
                PortalAttempt.state_digest == state_digest,
                PortalAttempt.browser_digest == browser_digest,
                PortalAttempt.generation == binding.generation,
                PortalAttempt.expires_at > self.clock(),
            ).returning(PortalAttempt))
            if attempt is None:
                raise AuthError("invalid_token")
        key_id, separator, encoded = attempt.verifier.partition(".")
        if not separator:
            raise AuthError("invalid_token")
        try:
            sealed = base64.b64decode(encoded, altchars=b"-_", validate=True)
        except ValueError:
            raise AuthError("service_unavailable") from None
        payload = self.cipher.open(key_id, sealed, self._verifier_context(state_digest))
        visitor = None
        if TOKEN_PATTERN.fullmatch(payload):
            verifier = payload
        else:
            data = json.loads(payload)
            verifier = data["verifier"]
            visitor = VisitorContext(
                UUID(data["visitor_id"]), datetime.fromisoformat(data["cookie_issued_at"]),
                datetime.fromisoformat(data["received_at"]), UUID(data["request_id"]),
            )
        return ConsumedAttempt(browser_digest, attempt.generation, verifier, attempt.return_path, attempt.expires_at, visitor)


    def owner_for(self, scope: PortalScope, portal_user: UUID) -> LocalOwner:
        with unit_of_work(self.engine) as db:
            owner, _ = self._owner_for(db, _scope_key(scope, portal_user))
            return owner

    def _owner_for(self, db, key: dict) -> tuple[LocalOwner, bool]:
        # Serialize first mapping creation independently of the policy floor.
        # Existing account mutations lock User before acquiring that floor.
        scope_lock = json.dumps([str(value) for value in key.values()])
        db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:scope, 0))"),
                   {"scope": "portal-owner:" + scope_lock})
        user = db.scalar(select(User).join(PortalUser, PortalUser.user_id == User.id).where(
            *(getattr(PortalUser, field) == value for field, value in key.items())
        ).with_for_update(read=True, key_share=True, of=User))
        db.execute(insert(PortalPolicyFloor).values(**key, revision=0).on_conflict_do_nothing())
        db.get(PortalPolicyFloor, key, with_for_update=True)
        if user is not None:
            return LocalOwner(user.id, user.owner_id), False
        owner = Owner(id=uuid4(), kind="user")
        db.add(owner)
        db.flush()
        user = User(id=uuid4(), owner_id=owner.id, created_at=owner.created_at, email_verified_at=owner.created_at)
        db.add(user)
        db.flush()
        db.add(PortalUser(**key, user_id=user.id))
        append_domain_event(db, name="account_registered", owner_id=owner.id,
                            domain_key=registration_key(owner.id), occurred_at=user.created_at,
                            properties={}, environment=self.metrics_environment)
        # Portal authorization accepts only an email-verified parent identity.
        append_domain_event(db, name="email_verified", owner_id=owner.id,
                            domain_key=verification_key(owner.id), occurred_at=user.email_verified_at,
                            properties={}, environment=self.metrics_environment)
        return LocalOwner(user.id, owner.id), True

    def observe_revision(self, scope: PortalScope, portal_user: UUID, revision: int) -> bool:
        with unit_of_work(self.engine) as db:
            floor = insert(PortalPolicyFloor).values(**_scope_key(scope, portal_user), revision=revision)
            accepted = db.scalar(floor.on_conflict_do_update(
                index_elements=list(PortalPolicyFloor.__table__.primary_key.columns),
                set_={"revision": floor.excluded.revision},
                where=PortalPolicyFloor.revision <= floor.excluded.revision,
            ).returning(PortalPolicyFloor.revision))
        return accepted is not None

    def install(
        self, attempt: ConsumedAttempt, scope: PortalScope, portal_user: UUID,
        token: str, deadline: datetime, revision: int | None = None,
    ) -> IssuedSession:
        raw = self.crypto.new_token()
        csrf = self.crypto.session_csrf(raw)
        session_id = uuid4()
        with unit_of_work(self.engine) as db:
            binding = db.get(PortalBrowser, attempt.browser_digest, with_for_update=True)
            if binding is None or binding.generation != attempt.generation:
                raise AuthError("invalid_token")
            deadline = min(deadline, binding.retain_until)

            def require_live_deadlines():
                now = self.clock()
                if now >= attempt.expires_at:
                    raise AuthError("invalid_token")
                if now >= deadline:
                    raise AuthError("portal_expired")

            require_live_deadlines()
            key = _scope_key(scope, portal_user)
            owner, new_account = self._owner_for(db, key)
            entry_locale = parse_qs(urlsplit(attempt.return_path).query).get("entryLocale")
            if new_account and entry_locale in (["en"], ["ru"]):
                save_preferences(db, owner.owner_id, Preferences(locale=entry_locale[0]))
            if revision is not None and db.get(PortalPolicyFloor, key).revision > revision:
                raise AuthError("service_unavailable")
            # Owner and policy locks can outlast either authorization deadline.
            require_live_deadlines()
            self._retire_browser_session(db, binding.digest)
            binding.generation = uuid4()
            db.add(AuthSession(
                id=session_id, user_id=owner.user_id, kind="web", token_digest=self.crypto.digest(raw),
                csrf_digest=self.crypto.digest(csrf), expires_at=deadline,
            ))
            db.flush()
            db.add(PortalCredential(
                session_id=session_id, browser_digest=binding.digest, generation=binding.generation,
                key_id=self.cipher.key_id, ciphertext=self.cipher.seal(token, session_id.bytes),
                hard_deadline=deadline,
            ))
            # If retirement itself waited on another transaction, roll it back on expiry.
            require_live_deadlines()
        principal = Principal(owner.user_id, owner.owner_id, session_id, "web", None, True, revision)
        return IssuedSession(principal, raw, csrf, deadline, new_account=new_account)

    def renew_browser(self, raw: str, deadline: datetime) -> str:
        value = f"{deadline.timestamp():.6f}.{raw}"
        return b64(self.cipher.seal(value, b"portal-browser-renewal"))

    def current_browser(self, raw: str, renewed: list[str]) -> str:
        now = self.clock().timestamp()
        current = (now, "")
        for value in renewed:
            if not 100 <= len(value) <= 144:
                continue
            try:
                sealed = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
                payload = self.cipher.open(self.cipher.key_id, sealed, b"portal-browser-renewal")
                deadline, token = payload.rsplit(".", 1)
                expiry = float(deadline)
                if expiry > current[0] and TOKEN_PATTERN.fullmatch(token):
                    current = (expiry, token)
            except (AuthError, ValueError):
                continue
        return current[1] or (raw if TOKEN_PATTERN.fullmatch(raw) else "")

    def select_cookie(self, browser: str, cookies: dict[UUID, str]) -> str | None:
        if not TOKEN_PATTERN.fullmatch(browser):
            return None
        with unit_of_work(self.engine) as db:
            row = db.execute(select(AuthSession.id, AuthSession.token_digest)
                .join(PortalCredential, PortalCredential.session_id == AuthSession.id)
                .where(PortalCredential.browser_digest == self._digest(browser))).one_or_none()
        if row is None:
            return None
        raw = cookies.get(row.id, "")
        if TOKEN_PATTERN.fullmatch(raw) and self.crypto.digest(raw) == row.token_digest:
            return raw
        return None

    def resolve(self, raw: str, portal: PortalPort) -> IssuedSession:
        if not TOKEN_PATTERN.fullmatch(raw):
            raise AuthError("unauthenticated")
        with unit_of_work(self.engine) as db:
            row = db.execute(select(AuthSession, PortalCredential, PortalUser, User).outerjoin(
                PortalCredential, PortalCredential.session_id == AuthSession.id
            ).join(PortalUser, PortalUser.user_id == AuthSession.user_id).join(
                User, User.id == AuthSession.user_id
            ).where(AuthSession.token_digest == self.crypto.digest(raw))).one_or_none()
        if row is None:
            raise AuthError("unauthenticated")
        session, credential, mapping, user = row
        if session.revoked_at is not None:
            raise AuthError("portal_revoked", revoked_account_id=user.id)
        if session.expires_at <= self.clock():
            raise AuthError("portal_expired")
        if credential is None:
            raise AuthError("unauthenticated")
        scope = PortalScope(mapping.consumer_id, mapping.tenant_id, mapping.region)
        token = self.cipher.open(credential.key_id, credential.ciphertext, session.id.bytes)
        try:
            verified = portal.introspect(token, mapping.portal_user_id)
        except PortalExpired:
            self._end(session.id, revoked=False)
            raise AuthError("portal_expired") from None
        except PortalRevoked:
            self._end(session.id, revoked=True)
            raise AuthError("portal_revoked", revoked_account_id=user.id) from None
        except PortalUnavailable as error:
            raise AuthError("service_unavailable", retry_after=error.retry_after, logout_account_id=user.id) from None
        if verified.scope != scope or verified.user_id != mapping.portal_user_id:
            raise AuthError("service_unavailable", logout_account_id=user.id)
        revision = verified.consumer_policy_revision
        if not self.observe_revision(scope, mapping.portal_user_id, revision):
            raise AuthError("service_unavailable", logout_account_id=user.id)
        with unit_of_work(self.engine) as db:
            floor = db.get(PortalPolicyFloor, _scope_key(scope, mapping.portal_user_id), with_for_update=True)
            current = db.get(AuthSession, session.id, with_for_update=True)
            if floor.revision > revision:
                raise AuthError("service_unavailable", logout_account_id=user.id)
            if current is None or current.revoked_at is not None:
                raise AuthError("portal_revoked", revoked_account_id=user.id)
            deadline = min(current.expires_at, verified.valid_until, credential.hard_deadline)
            current.expires_at = deadline
        if deadline <= self.clock():
            raise AuthError("portal_expired")
        principal = Principal(user.id, user.owner_id, session.id, "web", None, True, revision)
        return IssuedSession(principal, raw, self.crypto.session_csrf(raw), deadline)

    def logout(self, browser: str, raw: str = "") -> None:
        """End the submitted session without retiring a later sign-in."""
        digest = self._digest(browser) if TOKEN_PATTERN.fullmatch(browser) else None
        with unit_of_work(self.engine) as db:
            session_id = None
            if TOKEN_PATTERN.fullmatch(raw):
                session_id = db.scalar(select(AuthSession.id).where(
                    AuthSession.token_digest == self.crypto.digest(raw)
                ))
                if session_id is not None:
                    session_browser = db.scalar(select(PortalCredential.browser_digest).where(
                        PortalCredential.session_id == session_id
                    ))
                    digest = session_browser or digest
            if digest is None:
                return
            binding = db.get(PortalBrowser, digest, with_for_update=True)
            if binding is None:
                return
            current = db.scalar(select(PortalCredential.session_id).where(
                PortalCredential.browser_digest == digest
            ))
            # A session-scoped retry can only act while that session is still
            # attached to this binding. An anonymous logout can cancel an attempt.
            if current != session_id or (current is None and raw):
                return
            binding.generation = uuid4()
            self._retire_browser_session(db, digest)
            db.execute(delete(PortalAttempt).where(PortalAttempt.browser_digest == digest))

    def cleanup(self, limit: int = 100) -> None:
        with unit_of_work(self.engine) as db:
            prune_portal_storage(db, self.clock(), limit, execute=True)

    @staticmethod
    def _end_session(db, session_id: UUID, now: datetime, *, revoked: bool, keep_revoked_binding: bool = False) -> None:
        session = db.get(AuthSession, session_id, with_for_update=True)
        if session is None or session.revoked_at is not None and not revoked:
            return
        if revoked:
            AuthRepository(db).revoke_sessions(session.user_id, now, session_id=session_id)
        else:
            session.expires_at = min(session.expires_at, now)
        if keep_revoked_binding:
            # Keep the browser/session association until expiry or replacement.
            # A matching cookie can identify revocation even after the response is lost.
            db.execute(update(PortalCredential).where(PortalCredential.session_id == session_id)
                       .values(ciphertext=b"", key_id=""))
        else:
            db.execute(delete(PortalCredential).where(PortalCredential.session_id == session_id))

    def _end(self, session_id: UUID, *, revoked: bool) -> None:
        with unit_of_work(self.engine) as db:
            self._end_session(db, session_id, self.clock(), revoked=revoked, keep_revoked_binding=revoked)

    def _retire_browser_session(self, db, browser_digest: str) -> None:
        old = db.scalar(select(PortalCredential.session_id).where(
            PortalCredential.browser_digest == browser_digest
        ))
        if old is not None:
            self._end_session(db, old, self.clock(), revoked=True)

    @staticmethod
    def _verifier_context(state_digest: str) -> bytes:
        return b"portal-pkce:" + state_digest.encode("ascii")

    def _digest(self, raw: str) -> str:
        if not TOKEN_PATTERN.fullmatch(raw):
            raise AuthError("invalid_token")
        return self.crypto.digest(raw)
