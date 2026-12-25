"""Conservatively close abandoned synchronous extraction attempts."""
from datetime import timedelta
from sqlalchemy import select

from .models import Owner, ProviderCall
from .budget_repository import BudgetRepository
from ..llm.types import ProviderReply

# Extraction has a pinned 22s deadline / 20s physical timeout. Two minutes also
# allows DB settlement and process shutdown; younger attempts remain live.
EXTRACTION_RECOVERY_AFTER = timedelta(minutes=2)


def recover_extractions(session, *, now, limit=100, owner_id=None, execute=True):
    conditions = (ProviderCall.operation == 'extraction.text', ProviderCall.job_id.is_(None),
        ProviderCall.owner_id.is_not(None), ProviderCall.state == 'started',
        ProviderCall.created_at < now - EXTRACTION_RECOVERY_AFTER)
    query = select(ProviderCall.id, ProviderCall.owner_id).where(*conditions)
    if owner_id is not None:
        query = query.where(ProviderCall.owner_id == owner_id)
    rows = session.execute(query.order_by(ProviderCall.owner_id, ProviderCall.id).limit(limit)).all()
    count = 0
    for identifier, owner in rows:
        # Same owner lock as finish/claim/deletion. Skip live contention rather
        # than waiting with another owner's accounting windows already locked.
        if session.scalar(select(Owner.id).where(Owner.id == owner).with_for_update(skip_locked=True)) is None:
            continue
        row = session.scalar(select(ProviderCall).where(ProviderCall.id == identifier, *conditions)
            .execution_options(populate_existing=True))
        if row is None:
            continue
        count += 1
        if execute:
            BudgetRepository(session).settle(identifier,
                reply=ProviderReply('', None, None, None, None), outcome='unknown', now=now)
            row.state, row.error_code, row.finished_at = 'unknown', 'process_lost', now
            row.cost_basis, row.cost_reason = 'unknown', 'process_lost'
    session.flush()
    return count
