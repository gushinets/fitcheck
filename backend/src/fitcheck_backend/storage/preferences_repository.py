from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..contracts.resources import Preferences, PreferencesUpdate, DraftResource
from .base import utcnow
from .models import Preference, Draft
from .payloads import encode_vacancy, decode_vacancy


def get_preferences(session: Session, owner_id: UUID) -> Preferences:
    value = session.get(Preference, owner_id)
    return Preferences(locale=value.locale if value is not None else 'en',
        verdictThreshold=value.verdict_threshold if value is not None else 70)


def save_preferences(session: Session, owner_id: UUID, value: Preferences | PreferencesUpdate) -> Preferences:
    changes = {'updated_at': utcnow()}
    if 'locale' in value.model_fields_set:
        changes['locale'] = value.locale
    if 'verdict_threshold' in value.model_fields_set:
        changes['verdict_threshold'] = value.verdict_threshold
    session.execute(insert(Preference).values(owner_id=owner_id, locale=value.locale, verdict_threshold=value.verdict_threshold)
        .on_conflict_do_update(index_elements=[Preference.owner_id], set_=changes))
    session.expire_all()
    return get_preferences(session, owner_id)


def get_draft(session: Session, owner_id: UUID) -> DraftResource | None:
    value = session.get(Draft, owner_id)
    if value is None:
        return None
    vacancy = decode_vacancy(value.vacancy)
    source = value.source
    raw = source['text'] if source and source.get('vacancyId') == vacancy.id else None
    return DraftResource(vacancy=vacancy, locale=value.locale,
        **({'rawSource': raw} if raw is not None else {}))


def save_draft(session: Session, owner_id: UUID, value: DraftResource | None) -> DraftResource | None:
    if value is None:
        session.execute(delete(Draft).where(Draft.owner_id == owner_id))
    else:
        previous = session.get(Draft, owner_id)
        source = previous.source if previous and previous.vacancy.get('id') == value.vacancy.id else None
        if source and source.get('vacancyId') != value.vacancy.id:
            source = None
        # Omission means an older client cannot round-trip this optional field.
        # Explicit empty text clears it; a new vacancy never inherits old source.
        if 'raw_source' in value.model_fields_set:
            source = {'vacancyId': value.vacancy.id, 'text': value.raw_source} if value.raw_source else None
        payload = encode_vacancy(value.vacancy)
        session.execute(insert(Draft).values(owner_id=owner_id, vacancy=payload, source=source, locale=value.locale)
            .on_conflict_do_update(index_elements=[Draft.owner_id],
                set_={'vacancy': payload, 'source': source, 'locale': value.locale, 'updated_at': utcnow()}))
        return value.model_copy(update={'raw_source': source['text'] if source else None})
    return value
