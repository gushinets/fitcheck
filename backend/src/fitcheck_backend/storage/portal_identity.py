"""FitCheck-owned browser attempts, delegated sessions, and identity scope."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, LargeBinary, String, Text, delete, select
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, UTCDateTime


class ScopedPortalUser:
    consumer_id: Mapped[str] = mapped_column(Text, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text, primary_key=True)
    region: Mapped[str] = mapped_column(Text, primary_key=True)
    portal_user_id: Mapped[UUID] = mapped_column(primary_key=True)


class PortalPolicyFloor(ScopedPortalUser, Base):
    __tablename__ = "portal_policy_floors"
    revision: Mapped[int] = mapped_column(BigInteger)
    __table_args__ = (
        CheckConstraint("revision BETWEEN 0 AND 9007199254740991", name="revision"),
    )


class PortalUser(ScopedPortalUser, Base):
    __tablename__ = "portal_users"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)


class PortalBrowser(Base):
    __tablename__ = "portal_browsers"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    generation: Mapped[UUID] = mapped_column(default=uuid4)
    retain_until: Mapped[datetime] = mapped_column(UTCDateTime, index=True)


class PortalAttempt(Base):
    __tablename__ = "portal_attempts"
    state_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    browser_digest: Mapped[str] = mapped_column(
        ForeignKey("portal_browsers.digest", ondelete="CASCADE"), index=True
    )
    generation: Mapped[UUID]
    verifier: Mapped[str] = mapped_column(Text)
    return_path: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)


class PortalCredential(Base):
    __tablename__ = "portal_credentials"
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("auth_sessions.id", ondelete="CASCADE"), primary_key=True
    )
    browser_digest: Mapped[str] = mapped_column(
        ForeignKey("portal_browsers.digest", ondelete="CASCADE"), unique=True
    )
    generation: Mapped[UUID]
    key_id: Mapped[str] = mapped_column(String(64))
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    hard_deadline: Mapped[datetime] = mapped_column(UTCDateTime)
    __table_args__ = (Index("ix_portal_credentials_hard_deadline", "hard_deadline"),)


def require_portal_revision(session, identity):
    # This lock is acquired before the local session row, in the same order
    # as PortalSessions.resolve. It spans admission and its database commit.
    if identity.portal_revision is None:
        return
    from ..auth.errors import AuthError

    scope = session.scalar(select(PortalUser).where(PortalUser.user_id == identity.user_id))
    if scope is None:
        raise AuthError("unauthenticated")
    floor = session.get(PortalPolicyFloor, (
        scope.consumer_id, scope.tenant_id, scope.region, scope.portal_user_id,
    ), with_for_update=True)
    if floor is None or floor.revision > identity.portal_revision:
        raise AuthError("service_unavailable")


def prune_portal_storage(session, now, limit, *, execute):
    from .identity import AuthSession

    stale_sessions = select(AuthSession.id).where(AuthSession.expires_at <= now)
    counts = {}
    for model, key, deadline, expired in (
        (PortalBrowser, PortalBrowser.digest, PortalBrowser.retain_until, PortalBrowser.retain_until <= now),
        (PortalAttempt, PortalAttempt.state_digest, PortalAttempt.expires_at, PortalAttempt.expires_at <= now),
        (PortalCredential, PortalCredential.session_id, PortalCredential.hard_deadline,
         (PortalCredential.hard_deadline <= now) | PortalCredential.session_id.in_(stale_sessions)),
    ):
        keys = session.scalars(
            select(key).where(expired).order_by(deadline, key).limit(limit).with_for_update(skip_locked=True)
        ).all()
        counts[model.__tablename__] = len(keys)
        if execute and keys:
            session.execute(delete(model).where(key.in_(keys)))
    return counts
