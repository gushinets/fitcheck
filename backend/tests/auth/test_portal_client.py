from uuid import UUID

import httpx
import pytest

from fitcheck_backend.integrations.anytoolai.client import (
    PortalClient, PortalCodeInvalid, PortalExpired, PortalRevoked, PortalUnavailable,
)
from fitcheck_backend.integrations.anytoolai.contracts import PortalScope


SCOPE = PortalScope("fitcheck", "test", "eu")
USER_ID = UUID("652f0f3b-720c-41d7-a06f-20658ddec9d5")
TOKEN = "T" * 43
IDENTITY = {
    "schema_version": 2,
    "consumer_id": SCOPE.consumer_id,
    "tenant_id": SCOPE.tenant_id,
    "region": SCOPE.region,
    "user_id": str(USER_ID),
    "consumer_policy_revision": 5,
    "valid_until": "2027-01-01T00:00:00Z",
}


def client(handler):
    return PortalClient(
        api_url="https://api.portal.invalid",
        authorize_url="https://portal.invalid/en/backend/authorize",
        service_key="fixture-service-key",
        scope=SCOPE,
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.parametrize("changes", [
    {"schema_version": 1}, {"schema_version": 2.0},
    {"user_id": "not-a-uuid"}, {"user_id": str(USER_ID).upper()},
    {"tenant_id": "other"}, {"region": "other"}, {"consumer_id": "other"},
    {"consumer_policy_revision": True}, {"consumer_policy_revision": 0},
    {"consumer_policy_revision": 2**53}, {"valid_until": "2027-01-01"},
    {"valid_until": "2027-02-30T00:00:00Z"}, {"unexpected": True},
])
def test_introspection_rejects_malformed_or_wrong_scope(changes):
    portal = client(lambda _: httpx.Response(200, json=IDENTITY | changes))
    with pytest.raises(PortalUnavailable):
        portal.introspect(TOKEN, USER_ID)


@pytest.mark.parametrize(("status", "code", "error"), [
    (401, "backend_delegation_expired", PortalExpired),
    (401, "backend_parent_authority_invalid", PortalRevoked),
    (401, "backend_session_code_invalid", PortalUnavailable),
    (401, "service_unauthorized", PortalUnavailable),
    (403, "backend_delegation_expired", PortalUnavailable),
    (429, "rate_limited", PortalUnavailable),
    (503, "internal_error", PortalUnavailable),
])
def test_introspection_classifies_authority_and_dependency_errors(status, code, error):
    portal = client(lambda _: httpx.Response(status, json={"detail": {"code": code}}))
    with pytest.raises(error):
        portal.introspect(TOKEN, USER_ID)


def test_wrong_owner_does_not_authorize():
    portal = client(lambda _: httpx.Response(200, json=IDENTITY))
    with pytest.raises(PortalUnavailable):
        portal.introspect(TOKEN, UUID(int=1))


def test_exchange_sends_exact_payload_only_once_after_timeout():
    import json

    requests = []

    def timeout(request):
        requests.append(request)
        raise httpx.ReadTimeout("transport detail", request=request)

    with pytest.raises(PortalUnavailable) as failure:
        client(timeout).exchange("C" * 43, "V" * 43)

    [request] = requests
    assert request.method == "POST"
    assert request.url.path == "/internal/v1/backend-sessions/exchange"
    assert request.headers["authorization"] == "Bearer fixture-service-key"
    assert json.loads(request.content) == {"code": "C" * 43, "code_verifier": "V" * 43}
    assert "transport detail" not in str(failure.value)


def test_exchange_only_recognizes_exact_code_refusal():
    for detail, error in [
        ({"detail": {"code": "backend_session_code_invalid"}}, PortalCodeInvalid),
        ({"detail": {"code": "backend_session_code_invalid", "extra": True}}, PortalUnavailable),
    ]:
        portal = client(lambda _: httpx.Response(401, json=detail))
        with pytest.raises(error):
            portal.exchange("C" * 43, "V" * 43)


def test_introspection_accepts_scoped_v2_response():
    portal = client(lambda _: httpx.Response(200, json=IDENTITY))
    result = portal.introspect(TOKEN, USER_ID)
    assert result.user_id == USER_ID
    assert result.consumer_policy_revision == 5

def test_begin_and_exchange_use_the_portal_contract():
    from urllib.parse import parse_qs, urlsplit

    response = dict(IDENTITY)
    response["expires_at"] = response.pop("valid_until")
    response.update(token_type="Bearer", access_token=TOKEN)
    portal = client(lambda _: httpx.Response(200, json=response))
    target = urlsplit(portal.begin("state", "challenge"))
    assert target.path == "/en/backend/authorize"
    assert parse_qs(target.query) == {
        "consumer_id": ["fitcheck"],
        "state": ["state"],
        "code_challenge": ["challenge"],
        "code_challenge_method": ["S256"],
    }
    result = portal.exchange("C" * 43, "V" * 43)
    assert result.access_token.get_secret_value() == TOKEN
    assert "access_token" not in result.model_dump()
    assert TOKEN not in repr(result)


def test_duplicate_identity_fields_do_not_authorize():
    import json

    response = json.dumps(IDENTITY)
    ambiguous = '{"consumer_id":"other",' + response[1:]
    portal = client(lambda _: httpx.Response(200, content=ambiguous))
    with pytest.raises(PortalUnavailable):
        portal.introspect(TOKEN, USER_ID)


def test_retry_after_prevents_further_calls_until_the_window_ends(monkeypatch):
    from fitcheck_backend.integrations.anytoolai import client as portal_module

    now = [100.0]
    monkeypatch.setattr(portal_module, "monotonic", lambda: now[0])
    requests = []

    def respond(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"Retry-After": "12"}, text="rate limited")
        return httpx.Response(200, json=IDENTITY)

    portal = client(respond)
    with pytest.raises(PortalUnavailable) as first:
        portal.introspect(TOKEN, USER_ID)
    assert first.value.retry_after == 12
    now[0] += 5
    with pytest.raises(PortalUnavailable) as limited:
        portal.exchange("C" * 43, "V" * 43)
    assert limited.value.retry_after == 7
    assert len(requests) == 1
    now[0] += 7
    assert portal.introspect(TOKEN, USER_ID).user_id == USER_ID
    assert len(requests) == 2
