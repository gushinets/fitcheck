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


def test_returning_install_waits_for_user_before_locking_policy_floor(sessions):
    from time import monotonic, sleep

    from sqlalchemy import text

    from fitcheck_backend.auth.service import active_session
    from fitcheck_backend.storage.auth_repository import AuthRepository
    from fitcheck_backend.storage.database import unit_of_work

    browser, portal_user = AuthCrypto.new_token(), uuid4()
    assert sessions.observe_revision(SCOPE, portal_user, 1)
    first = sessions.consume(browser, sessions.begin(browser, "/").state)
    issued = sessions.install(first, SCOPE, portal_user, "T" * 43, first.expires_at, revision=1)
    next_browser = AuthCrypto.new_token()
    second = sessions.consume(next_browser, sessions.begin(next_browser, "/").state)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with unit_of_work(sessions.engine) as db:
            db.execute(text("SET LOCAL lock_timeout = '4s'"))
            repo = AuthRepository(db)
            assert repo.lock_user(issued.principal.user_id) is not None
            pid = db.scalar(text("SELECT pg_backend_pid()"))
            login = pool.submit(sessions.install, second, SCOPE, portal_user, "U" * 43,
                                second.expires_at, 1)
            deadline = monotonic() + 4
            while not db.scalar(text("""
                SELECT EXISTS (SELECT 1 FROM pg_stat_activity
                               WHERE :pid = ANY(pg_blocking_pids(pid)))
            """), {"pid": pid}):
                assert monotonic() < deadline, "Returning sign-in did not wait for the user lock"
                db.execute(text("SELECT pg_stat_clear_snapshot()"))
                sleep(0.02)
            assert active_session(repo, issued.principal, utcnow()).id == issued.principal.session_id
        assert login.result(timeout=5).principal.user_id == issued.principal.user_id


def test_new_portal_account_records_one_verified_email_fact(sessions):
    from sqlalchemy import select

    from fitcheck_backend.storage.database import unit_of_work
    from fitcheck_backend.storage.identity import User
    from fitcheck_backend.storage.metrics import MetricJournal

    sessions.metrics_environment = "test"
    browser, portal_user = AuthCrypto.new_token(), uuid4()
    for _ in range(2):
        attempt = sessions.consume(browser, sessions.begin(browser, "/").state)
        issued = sessions.install(attempt, SCOPE, portal_user, "T" * 43, attempt.expires_at)

    with unit_of_work(sessions.engine) as db:
        events = list(db.scalars(select(MetricJournal).where(
            MetricJournal.subject_id == issued.principal.owner_id
        )))
        verified = db.get(User, issued.principal.user_id).email_verified_at
        assert len(events) == 2
        assert {event.name: event.occurred_at for event in events} == {
            "account_registered": verified, "email_verified": verified,
        }
