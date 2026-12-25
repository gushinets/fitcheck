"""Payment Portal delegated identity response models."""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


@dataclass(frozen=True)
class PortalScope:
    consumer_id: str
    tenant_id: str
    region: str


class PortalIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    schema_version: Literal[2]
    consumer_id: Annotated[str, Field(min_length=1)]
    tenant_id: Annotated[str, Field(min_length=1)]
    region: Annotated[str, Field(min_length=1)]
    user_id: UUID
    consumer_policy_revision: Annotated[int, Field(ge=1, le=2**53 - 1)]

    @field_validator("schema_version", mode="before")
    @classmethod
    def validate_version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("Invalid Portal schema version")
        return value

    @field_validator("user_id", mode="before")
    @classmethod
    def validate_user_id(cls, value: object) -> UUID:
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value
        ):
            raise ValueError("Invalid Portal user UUID")
        return UUID(value)

    @field_validator("expires_at", "valid_until", mode="before", check_fields=False)
    @classmethod
    def validate_deadline(cls, value: object) -> datetime:
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
            r"(?:\.[0-9]+)?(?:Z|\+00:00)", value
        ):
            raise ValueError("Invalid Portal UTC deadline")
        return datetime.fromisoformat(value)

    @property
    def scope(self) -> PortalScope:
        return PortalScope(self.consumer_id, self.tenant_id, self.region)


class PortalExchange(PortalIdentity):
    expires_at: datetime
    token_type: Literal["Bearer"]
    access_token: Annotated[SecretStr, Field(min_length=43, max_length=512, exclude=True)]


class PortalIntrospection(PortalIdentity):
    valid_until: datetime
