from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, CreatedMixin, IdentityMixin, UTCDateTime, utcnow


class Owner(IdentityMixin, CreatedMixin, Base):
    __tablename__ = "owners"
    kind: Mapped[str] = mapped_column(String(10))
    __table_args__ = (UniqueConstraint("id", "kind"), CheckConstraint("kind IN ('user','guest')", name="kind"))


class User(IdentityMixin, CreatedMixin, Base):
    __tablename__ = "users"
    owner_id: Mapped[UUID] = mapped_column(unique=True)
    owner_kind: Mapped[str] = mapped_column(String(10), default="user")
    normalized_email: Mapped[str | None] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(1024))
    email_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (
        ForeignKeyConstraint(["owner_id", "owner_kind"], ["owners.id", "owners.kind"], ondelete="CASCADE"),
        CheckConstraint("owner_kind = 'user'", name="kind"),
        CheckConstraint("normalized_email = lower(btrim(normalized_email)) AND length(normalized_email) > 0", name="normalized_email"),
    )


class Guest(IdentityMixin, CreatedMixin, Base):
    __tablename__ = "guests"
    owner_id: Mapped[UUID] = mapped_column(unique=True)
    owner_kind: Mapped[str] = mapped_column(String(10), default="guest")
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    claimed_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    claimed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    __table_args__ = (
        ForeignKeyConstraint(["owner_id", "owner_kind"], ["owners.id", "owners.kind"], ondelete="CASCADE"),
        CheckConstraint("owner_kind = 'guest'", name="kind"),
        CheckConstraint("(claimed_by_user_id IS NULL) = (claimed_at IS NULL)", name="claim_pair"),
        Index("ix_guests_expiry", "expires_at"),
    )


class AuthSession(IdentityMixin, CreatedMixin, Base):
    __tablename__ = "auth_sessions"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(10))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    __table_args__ = (CheckConstraint("kind = 'web'", name="kind"),
                      Index("ix_auth_sessions_expiry", "expires_at"))


class AuthToken(IdentityMixin, CreatedMixin, Base):
    __tablename__ = "auth_tokens"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[str] = mapped_column(String(30))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    consumed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    __table_args__ = (CheckConstraint("purpose IN ('verify_email','reset_password')", name="purpose"),
                      Index("ix_auth_tokens_expiry", "expires_at"))
