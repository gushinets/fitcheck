from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from fitcheck_backend.api.app import create_app
from fitcheck_backend.api.runtime import AuthRuntime
from fitcheck_backend.config import Settings
from fitcheck_backend.integrations.anytoolai.client import PortalExpired, PortalRevoked, PortalUnavailable
from fitcheck_backend.integrations.anytoolai.contracts import PortalExchange, PortalIntrospection
from fitcheck_backend.storage.base import utcnow


pytestmark = pytest.mark.integration
WEB = "https://fitcheck.example"
TOKEN = "S" * 43
ORIGIN = {"Origin": WEB}


class PortalFixture:
    def __init__(self):
        self.user = uuid4()
        self.inspections = 0
        self.exchanges = 0
        self.failure = None

    def begin(self, state, challenge):
        return f"https://portal.example/en/backend/authorize?state={state}&code_challenge={challenge}"

    def identity(self):
        return dict(schema_version=2, consumer_id="fitcheck", tenant_id="test", region="eu",
                    user_id=str(self.user), consumer_policy_revision=4)

    def exchange(self, code, verifier):
        self.exchanges += 1
        return PortalExchange.model_validate(self.identity() | dict(
            expires_at=(utcnow() + timedelta(minutes=10)).isoformat(), access_token=TOKEN, token_type="Bearer"
        ))

    def introspect(self, token, expected_user):
        assert token == TOKEN
        self.inspections += 1
        if self.failure:
            raise self.failure()
        return PortalIntrospection.model_validate(self.identity() | dict(
            valid_until=(utcnow() + timedelta(minutes=10)).isoformat()
        ))


@pytest.fixture
def website(engine):
    settings = Settings(
        env="production", auth_enabled=True, auth_secret="aa" * 32, auth_web_base_url=WEB, allowed_origins=[WEB],
        database_url=engine.url.render_as_string(hide_password=False),
        portal_api_url="https://api.portal.example", portal_authorize_url="https://portal.example/en/backend/authorize",
        portal_consumer_id="fitcheck", portal_tenant_id="test", portal_region="eu",
        portal_service_key="fixture", portal_credential_key="bb" * 32, portal_credential_key_id="fixture",
    )
    runtime = AuthRuntime(settings, engine=engine)
    portal = PortalFixture()
    runtime.portal = portal
    with TestClient(create_app(settings, auth_runtime=runtime), base_url=WEB) as client:
        yield client, portal


def start(client):
    csrf = client.get("/v1/auth/csrf", headers=ORIGIN).json()["csrfToken"]
    response = client.post("/v1/auth/portal/start", headers=ORIGIN | {"X-CSRF-Token": csrf}, json={"returnPath": "/"})
    assert response.status_code == 200, response.text
    return parse_qs(urlsplit(response.json()["authorizeUrl"]).query)["state"][0]


def exchange(client, state):
    csrf = client.get("/v1/auth/csrf", headers=ORIGIN).json()["csrfToken"]
    return client.post("/v1/auth/portal/exchange", headers=ORIGIN | {"X-CSRF-Token": csrf},
                       json={"code": "C" * 43, "state": state})


def test_exchange_inspects_immediately_and_replay_stays_local(website):
    client, portal = website
    state = start(client)
    response = exchange(client, state)
    assert response.status_code == 200, response.text
    assert (portal.exchanges, portal.inspections) == (1, 1)
    assert TOKEN not in response.text and TOKEN not in str(response.headers)
    cookie = response.headers["set-cookie"]
    assert "__Host-fitcheck_session_" in cookie and "HttpOnly" in cookie and "Secure" in cookie
    assert client.get("/v1/auth/session").json()["user"]["email"] is None
    assert portal.inspections == 2
    assert exchange(client, state).status_code == 400
    assert portal.exchanges == 1
    assert client.post("/v1/auth/login", json={"email": "test@example.com", "password": "old"}).status_code == 404


@pytest.mark.parametrize(("failure", "code"), [(PortalExpired, "portal_expired"), (PortalRevoked, "portal_revoked")])
def test_definitive_failure_ends_session(website, failure, code):
    client, portal = website
    assert exchange(client, start(client)).status_code == 200
    owner = client.get("/v1/auth/session").json()["user"]["id"]
    portal.failure = failure
    response = client.get("/v1/auth/session")
    assert response.status_code == 401 and response.json()["error"]["code"] == code
    expected = [{"code": "revoked_account", "location": [owner]}] if code == "portal_revoked" else []
    assert response.json()["error"]["details"] == expected
    portal.failure = None
    if code == "portal_revoked":
        # Discard the first failure response as if navigation interrupted it.
        inspections = portal.inspections
        restored = client.get("/v1/auth/session")
        assert restored.status_code == 401
        assert restored.json()["error"]["code"] == "portal_revoked"
        assert restored.json()["error"]["details"] == expected
        assert portal.inspections == inspections
        from sqlalchemy import select
        from fitcheck_backend.storage.database import unit_of_work
        from fitcheck_backend.storage.portal_identity import PortalCredential

        with unit_of_work(client.app.state.auth_runtime.engine) as db:
            credential = db.scalars(select(PortalCredential)).one()
            assert credential.ciphertext == b"" and credential.key_id == ""
    assert client.get("/v1/me").status_code == 401


def test_outage_preserves_session_and_local_logout_works(website):
    client, portal = website
    response = exchange(client, start(client))
    assert response.status_code == 200
    csrf = client.get("/v1/auth/session").json()["csrfToken"]
    portal.failure = PortalUnavailable
    assert client.get("/v1/me").status_code == 503
    portal.failure = None
    assert client.get("/v1/me").status_code == 200
    portal.failure = PortalUnavailable
    logout = client.post("/v1/auth/logout", headers=ORIGIN | {"X-CSRF-Token": csrf})
    assert logout.status_code == 204
    assert "set-cookie" not in logout.headers
    assert client.get("/v1/me").status_code == 401


def test_guest_toggle_uses_api_setting_and_rejects_old_guest_cookie(website):
    client, _ = website
    settings = client.app.state.settings
    assert client.get("/v1/auth/config").json() == {"guestEnabled": False}
    csrf = client.get("/v1/auth/csrf", headers=ORIGIN).json()["csrfToken"]
    headers = ORIGIN | {"X-CSRF-Token": csrf}
    assert client.post("/v1/guest-sessions", headers=headers).status_code == 503
    settings.guest_enabled = True
    assert client.get("/v1/auth/config").json() == {"guestEnabled": True}
    guest = client.post("/v1/guest-sessions", headers=headers)
    assert guest.status_code == 201
    settings.guest_enabled = False
    assert client.get("/v1/auth/config").json() == {"guestEnabled": False}
    assert client.get("/v1/quota?mode=guest").status_code == 403
    assert client.post("/v1/guest-sessions", headers=headers).status_code == 503


def test_wrong_browser_cannot_exchange_another_browser_state(website):
    client, portal = website
    state = start(client)
    with TestClient(create_app(client.app.state.settings, auth_runtime=client.app.state.auth_runtime), base_url=WEB) as stranger:
        start(stranger)
        assert exchange(stranger, state).status_code == 400
    assert portal.exchanges == 0
    assert exchange(client, state).status_code == 200
    assert portal.exchanges == 1


def test_stale_session_proof_cannot_read_the_next_account(website):
    client, portal = website
    assert exchange(client, start(client)).status_code == 200
    previous = client.get("/v1/auth/session").json()
    portal.user = uuid4()
    assert exchange(client, start(client)).status_code == 200
    response = client.get("/v1/me", headers={"X-CSRF-Token": previous["csrfToken"]})
    assert response.status_code == 409 and response.json()["error"]["code"] == "session_changed"
    assert client.get("/v1/auth/session").json()["user"]["id"] != previous["user"]["id"]


def test_repeated_starts_replace_only_observed_renewal_slots(website):
    client, _ = website
    prefix = "__Host-fitcheck_portal_browser_"
    for _ in range(5):
        state = start(client)
        assert len([name for name in client.cookies if name.startswith(prefix)]) == 1
        assert "__Host-fitcheck_portal_browser" not in client.cookies
    assert exchange(client, state).status_code == 200
    assert client.get("/v1/auth/session").status_code == 200


def test_late_first_start_does_not_invalidate_newer_exchange(website):
    older, _ = website
    with TestClient(older.app, base_url=WEB) as newer:
        start(older)
        state = start(newer)
        assert exchange(newer, state).is_success
        session = newer.get("/v1/auth/session").json()
        for name in older.cookies:
            if name.startswith("__Host-fitcheck_portal_browser"):
                newer.cookies.set(name, older.cookies[name], domain="fitcheck.example", path="/")
        assert newer.get("/v1/auth/session").json() == session
        logout = newer.post("/v1/auth/logout", headers=ORIGIN | {"X-CSRF-Token": session["csrfToken"]})
        assert logout.status_code == 204
        assert newer.get("/v1/auth/session").status_code == 401


def test_logout_proof_is_local_during_portal_cooldown(website):
    client, portal = website
    assert exchange(client, start(client)).status_code == 200
    owner = client.get("/v1/auth/session").json()["user"]["id"]
    portal.failure = lambda: PortalUnavailable(retry_after=12)
    from hashlib import sha256

    csrf = client.get("/v1/auth/csrf?logout=true", headers=ORIGIN).json()["csrfToken"]
    protected = client.get("/v1/auth/session")
    assert protected.status_code == 503
    assert protected.json()["error"]["details"] == [{
        "code": "logout_session_digest", "location": [sha256(csrf.encode()).hexdigest(), owner],
    }]
    assert protected.headers["retry-after"] == "12"
    inspections = portal.inspections
    assert client.get("/v1/auth/csrf?logout=true", headers={"Origin": "https://other.invalid"}).status_code == 403
    proof = client.get("/v1/auth/csrf?logout=true", headers=ORIGIN)
    assert proof.status_code == 200
    assert client.post("/v1/auth/logout", headers=ORIGIN | {
        "X-CSRF-Token": proof.json()["csrfToken"],
    }).status_code == 204
    assert portal.inspections == inspections
    assert client.get("/v1/me").status_code == 401


def test_stale_logout_does_not_clear_newer_session_cookie(website):
    from fitcheck_backend.auth.crypto import browser_cookie

    client, portal = website
    assert exchange(client, start(client)).status_code == 200
    first = client.get("/v1/auth/session").json()
    binding = browser_cookie(client.app.state.settings)
    old_cookies = "; ".join(
        f"{name}={client.cookies.get(name)}"
        for name in client.cookies.keys()
        if name.startswith(binding) or name.startswith("__Host-fitcheck_session_")
    )

    portal.user = uuid4()
    assert exchange(client, start(client)).status_code == 200
    second = client.get("/v1/auth/session").json()
    assert second["user"]["id"] != first["user"]["id"]

    response = client.post("/v1/auth/logout", headers=ORIGIN | {
        "Cookie": old_cookies, "X-CSRF-Token": first["csrfToken"],
    })
    assert response.status_code == 204
    assert "set-cookie" not in response.headers
    assert client.get("/v1/auth/session").json() == second


def test_late_exchange_cookies_cannot_replace_newer_session(website):
    from http.cookies import SimpleCookie

    client, portal = website
    first = exchange(client, start(client))
    assert first.status_code == 200
    older = SimpleCookie(first.headers.get_list("set-cookie")[0])
    portal.user = uuid4()
    second = exchange(client, start(client))
    assert second.status_code == 200
    current = client.get("/v1/auth/session").json()
    for name, cookie in older.items():
        client.cookies.set(name, cookie.value, domain="fitcheck.example", path="/")
    assert client.get("/v1/auth/session").json() == current


@pytest.mark.parametrize("same_user", [False, True])
def test_logout_does_not_fall_back_to_another_first_start(website, same_user):
    first, portal = website
    with TestClient(first.app, base_url=WEB) as second:
        # Neither start carries a browser binding from the other tab.
        first_state, second_state = start(first), start(second)
        first_user = portal.user
        assert exchange(first, first_state).is_success
        if not same_user:
            portal.user = uuid4()
        assert exchange(second, second_state).is_success
        active = second.get("/v1/auth/session")
        assert active.is_success
        # The delayed first exchange can add its session cookie after the second.
        for name in first.cookies:
            if name.startswith("__Host-fitcheck_session_"):
                second.cookies.set(name, first.cookies[name], domain="fitcheck.example", path="/")
        assert second.get("/v1/auth/session").json() == active.json()
        logout = second.post("/v1/auth/logout", headers=ORIGIN | {
            "X-CSRF-Token": active.json()["csrfToken"],
        })
        assert logout.status_code == 204
        portal.user = first_user
        assert second.get("/v1/auth/session").status_code == 401


def test_retry_of_completed_logout_preserves_a_new_portal_attempt(website):
    client, _ = website
    assert exchange(client, start(client)).is_success
    proof = client.get("/v1/auth/session").json()["csrfToken"]
    headers = ORIGIN | {"X-CSRF-Token": proof}
    # The first response is lost, so the original cookie and proof are retried.
    assert client.post("/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/v1/auth/session").status_code == 401
    newer = start(client)
    assert client.post("/v1/auth/logout", headers=headers).status_code == 204
    assert exchange(client, newer).is_success
    assert client.get("/v1/auth/session").is_success


def test_shared_ip_sign_in_budget_does_not_consume_logout_proof_capacity(website, monkeypatch):
    client, _ = website
    now = utcnow()
    limiter = client.app.state.auth_runtime.limiter
    monkeypatch.setattr(limiter, "clock", lambda: now)
    for _ in range(60):
        assert exchange(client, start(client)).is_success

    assert client.get("/v1/auth/csrf", headers=ORIGIN).status_code == 429
    proof = client.get("/v1/auth/csrf?logout=true", headers=ORIGIN)
    assert proof.is_success
    assert client.post("/v1/auth/logout", headers=ORIGIN | {
        "X-CSRF-Token": proof.json()["csrfToken"],
    }).status_code == 204
