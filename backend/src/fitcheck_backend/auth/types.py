from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import UUID

Clock = Callable[[], datetime]


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    owner_id: UUID
    session_id: UUID
    kind: Literal['web']
    email: str | None = field(repr=False)
    email_verified: bool
    portal_revision: int | None = None


@dataclass(frozen=True)
class IssuedSession:
    principal: Principal
    token: str = field(repr=False)
    csrf_token: str | None = field(repr=False)
    expires_at: datetime
    new_account: bool = False


@dataclass(frozen=True)
class MailMessage:
    recipient: str = field(repr=False)
    purpose: Literal['verify_email', 'reset_password']
    token: str = field(repr=False)
