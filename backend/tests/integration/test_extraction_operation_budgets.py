"""One extraction operation retains its financial budget across UTC midnight."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Barrier, Event
from uuid import uuid4

import pytest
from fitcheck_backend.config import Settings
from fitcheck_backend.extraction.ai import TextExtractor, extraction_policy
from fitcheck_backend.llm.errors import LlmError
from fitcheck_backend.llm.gateway import ProviderGateway
from fitcheck_backend.llm.types import ProviderReply
from fitcheck_backend.quotas.errors import QuotaError
from fitcheck_backend.quotas.policy import QuotaPolicy
from fitcheck_backend.storage.database import unit_of_work
from fitcheck_backend.storage.models import (
    BudgetWindow,
    CallReservation,
    Owner,
    ProviderCall,
)
from fitcheck_backend.storage.provider_repository import ProviderLedger
from llm_fakes import Adapter
from sqlalchemy import event, select
from test_persistent_budgets import BOUNDS
from test_provider_execution import attempt

pytestmark = pytest.mark.integration
BEFORE = datetime(2026, 1, 1, 23, 59, 58, tzinfo=UTC)
AFTER = BEFORE + timedelta(seconds=3)


def extraction(engine, storage_factory, *, kind='user', **limits):
    with unit_of_work(engine) as session:
        owner, identity, *_ = storage_factory(session, kind=kind)
        if kind == 'guest':
            identity.created_at = BEFORE - timedelta(hours=1)
            identity.expires_at = BEFORE + timedelta(days=1)
        identifier = owner.id
    now = [BEFORE]
    policy = replace(QuotaPolicy.from_settings(Settings()), **limits)
    ledger = ProviderLedger(engine, policy=policy, clock=lambda: now[0])
    submitted = replace(attempt(identifier, None), operation='extraction.text')
    return ledger, submitted, now


def reject(ledger, identifier):
    # Missing usage stays conservative, just like an invalid provider reply.
    ledger.finish(identifier, state='failed', input_tokens=None, output_tokens=None,
        cost=None, currency=None, latency_ms=0, error_code='invalid_output')


def operation_window(session, submitted):
    return session.scalars(select(BudgetWindow).where(BudgetWindow.scope == 'job',
        BudgetWindow.scope_key == str(submitted.operation_id))).one()


@pytest.mark.parametrize('second_time', [BEFORE + timedelta(seconds=1), AFTER], ids=['same-day', 'midnight'])
def test_one_call_operation_rejects_second_attempt(engine, storage_factory, second_time):
    ledger, submitted, now = extraction(engine, storage_factory, extraction_calls=1)
    reject(ledger, ledger.start(submitted, bounds=BOUNDS))
    now[0] = second_time
    with pytest.raises(QuotaError, match='budget_exceeded'):
        ledger.start(replace(submitted, physical_attempt=2, semantic_attempt=2), bounds=BOUNDS)
    with unit_of_work(engine) as session:
        assert operation_window(session, submitted).calls == 1
        assert len(session.scalars(select(ProviderCall)).all()) == 1
        assert len(session.scalars(select(BudgetWindow)).all()) == 3


@pytest.mark.parametrize('kind', ['user', 'guest'])
def test_two_attempts_share_one_operation_but_rotate_daily_windows(engine, storage_factory, kind):
    ledger, submitted, now = extraction(engine, storage_factory, kind=kind, extraction_calls=2)
    first = ledger.start(submitted, bounds=BOUNDS)
    reject(ledger, first)
    with unit_of_work(engine) as session:
        original = operation_window(session, submitted).id
    now[0] = AFTER
    second = ledger.start(replace(submitted, physical_attempt=2, semantic_attempt=2), bounds=BOUNDS)
    with unit_of_work(engine) as session:
        operation = operation_window(session, submitted)
        assert operation.id == original
        assert (operation.calls, operation.exposure_tokens, operation.exposure_usd) == (2, 400, Decimal('.002'))
        assert operation.expires_at > AFTER
        for identifier in (first, second):
            assert session.scalar(select(CallReservation).where(CallReservation.provider_call_id == identifier,
                CallReservation.window_id == original)) is not None
        deployment = session.scalars(select(BudgetWindow).where(BudgetWindow.scope == 'deployment')
            .order_by(BudgetWindow.window_start)).all()
        assert [window.calls for window in deployment] == [1, 1]
        assert [window.window_start for window in deployment] == [
            BEFORE.replace(hour=0, minute=0, second=0), AFTER.replace(hour=0, minute=0, second=0)]
        owner = session.scalars(select(BudgetWindow).where(BudgetWindow.scope == 'owner')
            .order_by(BudgetWindow.window_start)).all()
        assert [window.calls for window in owner] == ([2] if kind == 'guest' else [1, 1])
        if kind == 'guest':
            assert owner[0].window_start == BEFORE - timedelta(hours=1)
            assert owner[0].expires_at == BEFORE + timedelta(days=1)


@pytest.mark.parametrize('limits', [{'extraction_tokens': 300}, {'extraction_usd': Decimal('.0015')}],
    ids=['tokens', 'USD'])
def test_cumulative_operation_exposure_cannot_reset_at_midnight(engine, storage_factory, limits):
    ledger, submitted, now = extraction(engine, storage_factory, **limits)
    reject(ledger, ledger.start(submitted, bounds=BOUNDS))
    now[0] = AFTER
    with pytest.raises(QuotaError, match='budget_exceeded'):
        ledger.start(replace(submitted, physical_attempt=2, semantic_attempt=2), bounds=BOUNDS)
    with unit_of_work(engine) as session:
        window = operation_window(session, submitted)
        assert (window.calls, window.exposure_tokens, window.exposure_usd) == (1, 200, BOUNDS.usd)
        assert len(session.scalars(select(ProviderCall)).all()) == 1


def test_distinct_operations_have_independent_budgets_across_midnight(engine, storage_factory):
    ledger, submitted, now = extraction(engine, storage_factory, extraction_calls=1)
    reject(ledger, ledger.start(submitted, bounds=BOUNDS))
    now[0] = AFTER
    second = replace(submitted, operation_id=uuid4())
    ledger.start(second, bounds=BOUNDS)
    with unit_of_work(engine) as session:
        assert operation_window(session, submitted).calls == operation_window(session, second).calls == 1
        assert operation_window(session, submitted).id != operation_window(session, second).id


@pytest.mark.parametrize('field', ['deployment_daily_usd', 'account_daily_usd'])
def test_daily_financial_caps_still_roll_over_at_utc_midnight(engine, storage_factory, field):
    ledger, submitted, now = extraction(engine, storage_factory, **{field: BOUNDS.usd})
    reject(ledger, ledger.start(submitted, bounds=BOUNDS))
    now[0] = AFTER
    ledger.start(replace(submitted, physical_attempt=2, semantic_attempt=2), bounds=BOUNDS)
    with pytest.raises(QuotaError, match='budget_exceeded'):
        ledger.start(replace(submitted, operation_id=uuid4()), bounds=BOUNDS)
    with unit_of_work(engine) as session:
        assert operation_window(session, submitted).calls == 2
        assert len(session.scalars(select(ProviderCall)).all()) == 2


def test_parallel_retries_do_not_reset_the_operation_cap(engine, storage_factory):
    ledger, submitted, now = extraction(engine, storage_factory, extraction_calls=2)
    reject(ledger, ledger.start(submitted, bounds=BOUNDS))
    now[0] = AFTER
    barrier = Barrier(2)

    def send(number):
        barrier.wait(timeout=5)
        try:
            ledger.start(replace(submitted, physical_attempt=number, semantic_attempt=2), bounds=BOUNDS)
            return 'ok'
        except QuotaError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(send, [2, 3])) == ['budget_exceeded', 'ok']
    with unit_of_work(engine) as session:
        assert operation_window(session, submitted).calls == 2
        assert len(session.scalars(select(ProviderCall)).all()) == 2


@pytest.mark.parametrize('second_time', [BEFORE + timedelta(seconds=1), AFTER], ids=['same-day', 'midnight'])
def test_real_text_retry_reports_budget_exceeded_without_a_second_physical_send(
    engine, storage_factory, monkeypatch, second_time
):
    ledger, _, now = extraction(engine, storage_factory, extraction_calls=1)
    monkeypatch.setattr('fitcheck_backend.llm.gateway.upper_call_bounds', lambda **_: BOUNDS)

    class MidnightAdapter(Adapter):
        async def complete(self, **kwargs):
            result = await super().complete(**kwargs)
            now[0] = second_time
            return result

    adapter = MidnightAdapter([ProviderReply('{}', None, None, None, None),
        ProviderReply('{"title":"Build API","skills":[],"payment":null}', None, None, None, None)])
    gateway = ProviderGateway(adapter, ledger)
    with unit_of_work(engine) as session:
        owner = session.scalar(select(Owner.id))
    with pytest.raises(LlmError) as rejected:
        asyncio.run(TextExtractor(gateway, extraction_policy()).extract(owner, 'Build an API for a production project.'))
    assert rejected.value.code == 'budget_exceeded'
    assert len(adapter.calls) == 1
    with unit_of_work(engine) as session:
        calls = session.scalars(select(ProviderCall)).all()
        assert len(calls) == 1 and (calls[0].state, calls[0].error_code) == ('failed', 'invalid_output')


def test_midnight_during_window_lock_retries_daily_admission_without_resetting_operation(engine, storage_factory):
    ledger, submitted, now = extraction(engine, storage_factory, extraction_calls=2)
    reject(ledger, ledger.start(submitted, bounds=BOUNDS))
    waiting = Event()

    def observe(conn, cursor, sql, params, context, many):
        if sql.startswith('INSERT INTO budget_windows'):
            waiting.set()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with unit_of_work(engine) as session:
            session.scalar(select(BudgetWindow).where(BudgetWindow.scope == 'deployment').with_for_update())
            event.listen(engine, 'before_cursor_execute', observe)
            try:
                pending = pool.submit(ledger.start, replace(submitted,
                    physical_attempt=2, semantic_attempt=2), bounds=BOUNDS)
                assert waiting.wait(5)
                now[0] = AFTER
            finally:
                event.remove(engine, 'before_cursor_execute', observe)
        pending.result(timeout=10)
    with unit_of_work(engine) as session:
        assert operation_window(session, submitted).calls == 2
        for scope in ('deployment', 'owner'):
            windows = session.scalars(select(BudgetWindow).where(BudgetWindow.scope == scope)
                .order_by(BudgetWindow.window_start)).all()
            assert [window.calls for window in windows] == [1, 1]
        assert len(session.scalars(select(ProviderCall)).all()) == 2
