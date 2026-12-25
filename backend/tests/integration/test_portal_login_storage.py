from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import uuid4

import pytest

from fitcheck_backend.auth.crypto import AuthCrypto
from fitcheck_backend.auth.errors import AuthError
from fitcheck_backend.auth.portal_secrets import CredentialCipher
from fitcheck_backend.auth.portal_service import PortalSessions
from fitcheck_backend.integrations.anytoolai.contracts import PortalScope
from fitcheck_backend.storage.base import utcnow


pytestmark = pytest.mark.integration
SCOPE = PortalScope("fitcheck-fixture", "tenant", "region")


@pytest.fixture
def sessions(engine):
    return PortalSessions(engine, AuthCrypto(b"a" * 32, utcnow), CredentialCipher("fixture", b"b" * 32), utcnow)


def test_scoped_user_creation_converges(sessions):
    portal_user = uuid4()
    with ThreadPoolExecutor(max_workers=2) as pool:
        owners = list(pool.map(lambda _: sessions.owner_for(SCOPE, portal_user), range(2)))
    assert owners[0] == owners[1]
    assert sessions.owner_for(replace(SCOPE, tenant_id="other"), portal_user) != owners[0]


def test_wrong_browser_and_concurrent_replay(sessions):
    browser = AuthCrypto.new_token()
    attempt = sessions.begin(browser, "/")
    with pytest.raises(AuthError, match="invalid_token"):
        sessions.consume(AuthCrypto.new_token(), attempt.state)

    def consume():
        try:
            return sessions.consume(browser, attempt.state)
        except AuthError as error:
            assert error.code == "invalid_token"
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: consume(), range(2)))
    assert sum(result is not None for result in results) == 1


def test_logout_invalidates_consumed_attempt(sessions):
    browser = AuthCrypto.new_token()
    attempt = sessions.begin(browser, "/")
    consumed = sessions.consume(browser, attempt.state)
    sessions.logout(browser)
    with pytest.raises(AuthError, match="invalid_token"):
        sessions.install(consumed, SCOPE, uuid4(), "T" * 43, consumed.expires_at)


def test_policy_floor_is_monotonic(sessions):
    user = uuid4()
    assert sessions.observe_revision(SCOPE, user, 15)
    assert not sessions.observe_revision(SCOPE, user, 14)
    assert sessions.observe_revision(SCOPE, user, 15)
    assert sessions.observe_revision(SCOPE, user, 16)
    assert not sessions.observe_revision(SCOPE, user, 15)


def test_wrong_key_fails_without_credential_in_error():
    raw = "private-fixture-token"
    value = CredentialCipher("fixture", b"b" * 32).seal(raw, b"session")
    assert raw.encode() not in value
    with pytest.raises(AuthError, match="service_unavailable") as error:
        CredentialCipher("fixture", b"c" * 32).open("fixture", value, b"session")
    assert raw not in str(error.value)
