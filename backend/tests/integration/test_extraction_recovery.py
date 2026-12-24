from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select
from fitcheck_backend.storage.database import unit_of_work
from fitcheck_backend.storage.base import utcnow
from fitcheck_backend.storage.models import Owner, Guest, ProviderCall, BudgetWindow, CallReservation
from fitcheck_backend.storage.provider_repository import ProviderLedger
from fitcheck_backend.storage.provider_recovery import recover_extractions
from fitcheck_backend.operations.retention import cleanup
from test_provider_execution import attempt
from test_persistent_budgets import BOUNDS, setup

pytestmark = pytest.mark.integration


def test_recovery_keeps_live_calls_and_conservative_spend_and_fences_late_finish(engine, storage_factory):
    owner, _ = setup(engine, storage_factory)
    ledger = ProviderLedger(engine)
    make = lambda: replace(attempt(owner, None), operation='extraction.text')
    stale = ledger.start(make(), bounds=BOUNDS)
    live = ledger.start(make(), bounds=BOUNDS)
    now = utcnow()
    with unit_of_work(engine) as session:
        session.get(ProviderCall, stale).created_at = now - timedelta(minutes=3)
    with unit_of_work(engine) as session:
        assert recover_extractions(session, now=now) == 1
        assert session.get(ProviderCall, stale).state == 'unknown'
        assert session.get(ProviderCall, live).state == 'started'
        assert all(r.status == 'unknown' for r in session.scalars(select(CallReservation).where(CallReservation.provider_call_id == stale)))
        exposure = {w.id: w.exposure_usd for w in session.scalars(select(BudgetWindow))}
    ledger.finish(stale, state='succeeded', input_tokens=1, output_tokens=1,
        cost=Decimal('0.000001'), currency='USD', latency_ms=1, error_code=None,
        cost_basis='estimated', rate_version=BOUNDS.rate_version, service_tier='default',
        processing_region='global', response_model='gpt-6-luna')
    with unit_of_work(engine) as session:
        assert session.get(ProviderCall, stale).error_code == 'process_lost'
        assert {w.id: w.exposure_usd for w in session.scalars(select(BudgetWindow))} == exposure
        assert recover_extractions(session, now=now) == 0


def test_retention_recovers_only_abandoned_extraction_and_can_delete_expired_guest(engine):
    now = utcnow()
    with unit_of_work(engine) as session:
        owner = Owner(kind='guest'); session.add(owner); session.flush()
        session.add(Guest(owner_id=owner.id, expires_at=now - timedelta(days=31)))
        call = ProviderCall(owner_id=owner.id, operation_id=uuid4(), request_key='dead-extraction',
            operation='extraction.text', provider='openai', model='gpt-6-luna', attempt=1,
            state='started', created_at=now - timedelta(days=32))
        session.add(call); session.flush()
        window = BudgetWindow(scope='deployment', scope_key='daily', window_start=now - timedelta(days=32),
            expires_at=now - timedelta(days=31), limit_calls=10, limit_tokens=1000,
            limit_usd=Decimal('1'), calls=1, exposure_tokens=200, exposure_usd=BOUNDS.usd)
        session.add(window); session.flush()
        session.add(CallReservation(provider_call_id=call.id, window_id=window.id,
            input_tokens=100, output_tokens=100, usd=BOUNDS.usd, rate_version=BOUNDS.rate_version, status='reserved'))
    assert cleanup(engine, now=now)['abandoned_extractions'] == 1
    with unit_of_work(engine) as session:
        assert session.get(ProviderCall, call.id).state == 'started'
    result = cleanup(engine, now=now, execute=True)
    assert result['abandoned_extractions'] == 1 and result['guests'] == 1
    with unit_of_work(engine) as session:
        assert session.get(Owner, owner.id) is None
        assert session.get(ProviderCall, call.id).state == 'unknown'
        assert session.get(BudgetWindow, window.id).exposure_usd == BOUNDS.usd


def test_recovery_skips_owner_locked_by_a_live_finisher(engine, storage_factory):
    owner, _ = setup(engine, storage_factory)
    ledger = ProviderLedger(engine)
    call = ledger.start(replace(attempt(owner, None), operation='extraction.text'), bounds=BOUNDS)
    now = utcnow()
    with unit_of_work(engine) as session:
        session.get(ProviderCall, call).created_at = now - timedelta(minutes=3)
    with unit_of_work(engine) as finisher:
        finisher.scalar(select(Owner.id).where(Owner.id == owner).with_for_update())
        with unit_of_work(engine) as recovery:
            assert recover_extractions(recovery, now=now) == 0
            assert recovery.get(ProviderCall, call).state == 'started'
    with unit_of_work(engine) as recovery:
        assert recover_extractions(recovery, now=now) == 1
