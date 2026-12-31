import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from fitcheck_backend.contracts.resources import ProfileUpdate, LegacyProfile
from fitcheck_backend.storage.payloads import encode_profile

DATA = json.loads((Path(__file__).parent / 'fixtures/domain.json').read_text())


def test_first_profile_requires_explicit_null_revision():
    value = ProfileUpdate.model_validate({'expectedRevision': None, 'profile': DATA['profile']})
    assert value.expected_revision is None
    assert value.model_dump()['expectedRevision'] is None
    with pytest.raises(ValidationError):
        ProfileUpdate.model_validate({'profile': DATA['profile']})


@pytest.mark.parametrize('revision', ['0', '-1', '01', '1.0', 'r1', '2147483648', 1, True])
def test_expected_revision_is_a_canonical_database_counter(revision):
    with pytest.raises(ValidationError):
        ProfileUpdate.model_validate({'expectedRevision': revision, 'profile': DATA['profile']})


def test_normalization_and_legacy_profile_use_same_storage_payload():
    legacy = LegacyProfile.model_validate({**DATA['profile'], 'desiredMonthlyIncome': 9000,
        'skills': [' React ', 'react', ' TypeScript ', 'Docker'], 'specialization': ' Frontend developer '})
    assert encode_profile(legacy) == DATA['profile']


@pytest.mark.parametrize('threshold', [49, 51, 91, 70.0, True, '70', None])
def test_invalid_personal_threshold_is_rejected(threshold):
    from fitcheck_backend.contracts.resources import Preferences
    with pytest.raises(ValidationError):
        Preferences(locale='en', verdictThreshold=threshold)


@pytest.mark.parametrize('threshold', range(50, 91, 5))
def test_valid_personal_thresholds_and_default(threshold):
    from fitcheck_backend.contracts.resources import Preferences
    assert Preferences(locale='en').verdict_threshold == 70
    assert Preferences(locale='ru', verdictThreshold=threshold).verdict_threshold == threshold


@pytest.mark.parametrize('payload', [{}, {'locale': None}, {'locale': 'fr'},
    *[{'verdictThreshold': value} for value in (None, 49, 51, 91, True, 70.0, '70')]])
def test_preferences_update_rejects_empty_or_invalid_patch(payload):
    from fitcheck_backend.contracts.resources import PreferencesUpdate
    with pytest.raises(ValidationError):
        PreferencesUpdate.model_validate(payload)


@pytest.mark.parametrize('payload,fields', [
    ({'locale': 'ru'}, {'locale'}),
    ({'verdictThreshold': 90}, {'verdict_threshold'}),
    ({'locale': 'en', 'verdictThreshold': 50}, {'locale', 'verdict_threshold'}),
])
def test_preferences_update_tracks_only_supplied_fields(payload, fields):
    from fitcheck_backend.contracts.resources import PreferencesUpdate
    assert PreferencesUpdate.model_validate(payload).model_fields_set == fields
