"""Server-side Payment Portal transport for delegated sign-in."""

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import ceil
from threading import Lock
from time import monotonic
from typing import Protocol
from urllib.parse import urlencode, urlsplit
from uuid import UUID

import httpx
from pydantic import ValidationError

from .contracts import PortalExchange, PortalIdentity, PortalIntrospection, PortalScope


class PortalUnavailable(Exception):
    """The provider did not return verifiable authority."""

    def __init__(self, message="Payment Portal unavailable", *, retry_after: int | None = None):
        super().__init__(message)
        self.retry_after = retry_after


def _retry_after(value: str | None) -> int | None:
    if not value:
        return None
    if value.isascii() and value.isdecimal() and len(value) <= 10:
        return int(value)
    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is None:
            return None
        return max(0, ceil((retry_at - datetime.now(UTC)).total_seconds()))
    except (ValueError, TypeError, OverflowError):
        return None


class PortalCodeInvalid(Exception):
    """The provider refused this authorization code."""


class PortalExpired(Exception):
    """The provider definitively reported delegation expiry."""


class PortalRevoked(Exception):
    """The provider definitively reported invalid parent authority."""


class PortalPort(Protocol):
    def begin(self, state: str, challenge: str) -> str: ...
    def exchange(self, code: str, verifier: str) -> PortalExchange: ...
    def introspect(self, token: str, expected_user: UUID) -> PortalIntrospection: ...


def _unique_json_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate Payment Portal field")
        result[key] = value
    return result


class PortalClient:
    def __init__(
        self,
        *,
        api_url: str,
        authorize_url: str,
        service_key: str,
        scope: PortalScope,
        transport: httpx.BaseTransport | None = None,
    ):
        api = urlsplit(api_url)
        authorize = urlsplit(authorize_url)
        for url in (api, authorize):
            local_http = url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}
            if (
                (url.scheme != "https" and not local_http)
                or not url.hostname or url.username is not None
                or url.query or url.fragment
            ):
                raise ValueError("Invalid Payment Portal endpoint")
        if (
            api.path not in ("", "/")
            or not authorize.path.endswith("/backend/authorize")
            or not service_key.strip()
            or not all((scope.consumer_id.strip(), scope.tenant_id.strip(), scope.region.strip()))
        ):
            raise ValueError("Incomplete Payment Portal configuration")
        self._api_url = api_url.rstrip("/")
        self._authorize_url = authorize_url
        self._service_key = service_key
        self._scope = scope
        self._transport = transport
        self._retry_until = 0.0
        self._retry_lock = Lock()

    def begin(self, state: str, challenge: str) -> str:
        query = urlencode({
            "consumer_id": self._scope.consumer_id,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        })
        return f"{self._authorize_url}?{query}"

    def exchange(self, code: str, verifier: str) -> PortalExchange:
        return self._request(
            "exchange", {"code": code, "code_verifier": verifier}, PortalExchange
        )

    def introspect(self, token: str, expected_user: UUID) -> PortalIntrospection:
        result = self._request("introspect", {"access_token": token}, PortalIntrospection)
        if result.user_id != expected_user:
            raise PortalUnavailable("Payment Portal returned a different identity")
        return result

    def _request[Identity: PortalIdentity](
        self, action: str, payload: dict[str, str], model: type[Identity]
    ) -> Identity:
        with self._retry_lock:
            remaining = ceil(self._retry_until - monotonic())
        if remaining > 0:
            raise PortalUnavailable(retry_after=remaining)
        try:
            with httpx.Client(
                transport=self._transport,
                timeout=3.0,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = client.post(
                    f"{self._api_url}/internal/v1/backend-sessions/{action}",
                    headers={"Authorization": f"Bearer {self._service_key}"},
                    json=payload,
                )
        except httpx.HTTPError:
            raise PortalUnavailable("Payment Portal request failed") from None

        if response.status_code != 200:
            retry_after = _retry_after(response.headers.get("Retry-After"))
            if retry_after is not None:
                with self._retry_lock:
                    self._retry_until = max(self._retry_until, monotonic() + retry_after)
            if response.status_code != 401:
                raise PortalUnavailable("Payment Portal request failed", retry_after=retry_after)
        else:
            retry_after = None
        try:
            body = response.json(object_pairs_hook=_unique_json_object)
        except ValueError:
            raise PortalUnavailable("Payment Portal request failed", retry_after=retry_after) from None

        if response.status_code == 401:
            if action == "exchange" and body == {"detail": {"code": "backend_session_code_invalid"}}:
                raise PortalCodeInvalid("Payment Portal refused the code")
            if action == "introspect":
                if body == {"detail": {"code": "backend_delegation_expired"}}:
                    raise PortalExpired("Payment Portal delegation expired")
                if body == {"detail": {"code": "backend_parent_authority_invalid"}}:
                    raise PortalRevoked("Payment Portal parent authority ended")

        if response.status_code != 200:
            raise PortalUnavailable("Payment Portal request failed", retry_after=retry_after)
        try:
            result = model.model_validate(body)
        except ValidationError:
            raise PortalUnavailable("Invalid Payment Portal response") from None
        if result.scope != self._scope:
            raise PortalUnavailable("Payment Portal returned a different scope")
        return result
