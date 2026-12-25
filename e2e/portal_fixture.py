"""Fixture-only delegated Portal authority for the loopback browser suite."""
import hashlib
from datetime import timedelta
from threading import Lock
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from fastapi.responses import RedirectResponse

from fitcheck_backend.auth.crypto import AuthCrypto, b64
from fitcheck_backend.integrations.anytoolai.client import PortalCodeInvalid, PortalExpired, PortalRevoked
from fitcheck_backend.integrations.anytoolai.contracts import PortalExchange, PortalIntrospection
from fitcheck_backend.storage.base import utcnow


def install_portal_fixture(app, runtime):
    launch = runtime.portal
    launches, pending, delegated = {}, {}, {}
    lock = Lock()

    def identity(owner):
        return dict(schema_version=2, consumer_id="fitcheck-e2e", tenant_id="test", region="local",
                    user_id=str(owner), consumer_policy_revision=1)

    class PortalFixture:
        def begin(self, state, challenge):
            code = AuthCrypto.new_token()
            callback = f"http://127.0.0.1:38153/auth/portal/callback#code={code}&state={state}"
            with lock:
                launches[state] = (code, challenge, callback)
            return launch.begin(state, challenge)

        def exchange(self, code, verifier):
            with lock:
                request = pending.pop(code, None)
                if request is None or request[0] != b64(hashlib.sha256(verifier.encode()).digest()):
                    raise PortalCodeInvalid()
                token = AuthCrypto.new_token()
                owner = request[1]
                deadline = utcnow() + timedelta(minutes=10)
                delegated[token] = (owner, deadline)
            return PortalExchange.model_validate(identity(owner) | dict(
                expires_at=deadline.isoformat(), access_token=token, token_type="Bearer"
            ))

        def introspect(self, token, expected_user):
            with lock:
                record = delegated.get(token)
            if record is None or record[0] != expected_user:
                raise PortalRevoked()
            owner, deadline = record
            if deadline <= utcnow():
                raise PortalExpired()
            return PortalIntrospection.model_validate(identity(owner) | dict(valid_until=deadline.isoformat()))

    runtime.portal = PortalFixture()

    @app.get("/en/backend/authorize")
    def authorize(consumer_id: str, state: str, code_challenge: str, code_challenge_method: str, fixture_user: str):
        if consumer_id != "fitcheck-e2e" or code_challenge_method != "S256":
            raise HTTPException(400)
        with lock:
            issued = launches.get(state)
            if issued is None or issued[1] != code_challenge:
                raise HTTPException(400)
            code, challenge, callback = launches.pop(state)
            pending[code] = (challenge, uuid5(NAMESPACE_URL, "fitcheck-e2e:" + fixture_user))
        return RedirectResponse(
            callback,
            headers={"Cache-Control": "no-store"},
        )
