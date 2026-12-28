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


@pytest.mark.parametrize("operation", ["returning_install", "suggestion_admission"])
def test_account_operations_wait_for_user_before_locking_policy_floor(sessions, operation):
    from time import monotonic, sleep

    from sqlalchemy import select, text
    from unittest.mock import Mock

    from fitcheck_backend.contracts.resources import SkillSuggestionStart
    from fitcheck_backend.guests.types import AccessIdentity
    from fitcheck_backend.jobs.admission import JobAdmission

    from fitcheck_backend.auth.service import active_session
    from fitcheck_backend.storage.auth_repository import AuthRepository
    from fitcheck_backend.storage.database import unit_of_work
    from fitcheck_backend.storage.identity import User

    browser, portal_user = AuthCrypto.new_token(), uuid4()
    assert sessions.observe_revision(SCOPE, portal_user, 1)
    first = sessions.consume(browser, sessions.begin(browser, "/").state)
    issued = sessions.install(first, SCOPE, portal_user, "T" * 43, first.expires_at, revision=1)
    next_browser = AuthCrypto.new_token()
    second = sessions.consume(next_browser, sessions.begin(next_browser, "/").state)

    def run_operation():
        if operation == "returning_install":
            result = sessions.install(second, SCOPE, portal_user, "U" * 43, second.expires_at, 1)
            assert result.principal.user_id == issued.principal.user_id
        else:
            admission = JobAdmission(sessions.engine, Mock())
            principal = issued.principal
            identity = AccessIdentity("account", principal.owner_id, principal.session_id,
                                      issued.expires_at, principal.user_id, principal.portal_revision)
            result = admission.start_suggestions(
                identity=identity, request=SkillSuggestionStart(specialization="Python", locale="en"),
                idempotency_key="suggestion", client_ip="127.0.0.1",
            )
            assert result.status == "queued"

    with ThreadPoolExecutor(max_workers=1) as pool:
        with unit_of_work(sessions.engine) as db:
            db.execute(text("SET LOCAL lock_timeout = '4s'"))
            repo = AuthRepository(db)
            assert db.scalar(select(User.id).where(User.id == issued.principal.user_id).with_for_update())
            pid = db.scalar(text("SELECT pg_backend_pid()"))
            pending = pool.submit(run_operation)
            deadline = monotonic() + 4
            while not db.scalar(text("""
                SELECT EXISTS (SELECT 1 FROM pg_stat_activity
                               WHERE :pid = ANY(pg_blocking_pids(pid)))
            """), {"pid": pid}):
                if pending.done():
                    pending.result()
                assert monotonic() < deadline, "Account operation did not wait for the user lock"
                db.execute(text("SELECT pg_stat_clear_snapshot()"))
                sleep(0.02)
            assert active_session(repo, issued.principal, utcnow).id == issued.principal.session_id
        pending.result(timeout=5)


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


@pytest.mark.parametrize("expired", ["attempt", "delegation"])
def test_install_keeps_current_session_when_deadline_passes_under_lock(sessions, monkeypatch, expired):
    from datetime import timedelta

    now = [utcnow()]
    monkeypatch.setattr(sessions, "clock", lambda: now[0])
    browser, portal_user = AuthCrypto.new_token(), uuid4()
    first = sessions.consume(browser, sessions.begin(browser, "/").state)
    current = sessions.install(first, SCOPE, portal_user, "T" * 43, now[0] + timedelta(hours=1))
    second = sessions.consume(browser, sessions.begin(browser, "/").state)
    deadline = now[0] + timedelta(seconds=1)
    if expired == "attempt":
        second = replace(second, expires_at=deadline)
        deadline = now[0] + timedelta(minutes=5)
    owner_for = sessions._owner_for

    def advance_clock(db, key):
        owner = owner_for(db, key)
        now[0] += timedelta(seconds=2)
        return owner

    monkeypatch.setattr(sessions, "_owner_for", advance_clock)
    with pytest.raises(AuthError, match="invalid_token" if expired == "attempt" else "portal_expired"):
        sessions.install(second, SCOPE, portal_user, "U" * 43, deadline)
    assert sessions.select_cookie(browser, {current.principal.session_id: current.token}) == current.token


@pytest.mark.parametrize("operation", ["profile_session", "account_job"])
@pytest.mark.parametrize("lock_table", ["portal_policy_floors", "auth_sessions"])
def test_account_session_expiring_during_lock_is_denied(sessions, monkeypatch, operation, lock_table):
    from datetime import timedelta
    from unittest.mock import Mock

    from fitcheck_backend.auth.service import active_session
    from fitcheck_backend.contracts.resources import SkillSuggestionStart
    from fitcheck_backend.guests.types import AccessIdentity
    from fitcheck_backend.jobs.admission import JobAdmission
    from sqlalchemy import event
    from fitcheck_backend.storage.auth_repository import AuthRepository
    from fitcheck_backend.storage.database import unit_of_work

    now = [utcnow()]
    clock = lambda: now[0]
    monkeypatch.setattr(sessions, "clock", clock)
    browser, portal_user = AuthCrypto.new_token(), uuid4()
    assert sessions.observe_revision(SCOPE, portal_user, 1)
    attempt = sessions.consume(browser, sessions.begin(browser, "/").state)
    issued = sessions.install(attempt, SCOPE, portal_user, "T" * 43, now[0] + timedelta(seconds=1), revision=1)
    principal = issued.principal
    def advance_clock_after_lock(_conn, _cursor, statement, _params, _context, _executemany):
        if f"FROM {lock_table}" in statement and "FOR UPDATE" in statement:
            now[0] += timedelta(seconds=2)

    event.listen(sessions.engine, "after_cursor_execute", advance_clock_after_lock)
    try:
        with pytest.raises(AuthError, match="portal_expired"):
            if operation == "profile_session":
                with unit_of_work(sessions.engine) as db:
                    active_session(AuthRepository(db), principal, clock)
            else:
                identity = AccessIdentity("account", principal.owner_id, principal.session_id,
                                          issued.expires_at, principal.user_id, principal.portal_revision)
                JobAdmission(sessions.engine, Mock(), clock=clock).start_suggestions(
                    identity=identity, request=SkillSuggestionStart(specialization="Python", locale="en"),
                    idempotency_key="after-expiry", client_ip="127.0.0.1",
                )
    finally:
        event.remove(sessions.engine, "after_cursor_execute", advance_clock_after_lock)
