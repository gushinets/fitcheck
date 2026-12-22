import pytest
from pydantic import ValidationError
from analysis_fixtures import DATA, input_value
from fitcheck_backend.contracts.domain import FreelancerProfile
from fitcheck_backend.contracts.resources import GuestAnalysisStart, ProfileUpdate
from fitcheck_backend.storage.payloads import encode_profile, decode_profile
from fitcheck_backend.analysis.grounding import build_strength_evidence


def minimal(**changes):
    return dict(specialization='Developer', skills=['Python', 'SQL', 'Docker'], preferredRate=25, **changes)


def test_minimal_profile_roundtrip_does_not_invent_optional_values():
    profile = ProfileUpdate(expectedRevision=None, profile=minimal()).profile
    restored = decode_profile(encode_profile(profile))
    assert restored.experience_years is None
    assert restored.english_level is None
    assert restored.work_formats == []
    assert decode_profile(encode_profile(restored)) == restored


@pytest.mark.parametrize('changes', [dict(skills=['Python', 'SQL']), dict(skills=['Python', 'python', 'SQL']), dict(preferredRate=0)])
def test_new_analysis_and_save_require_three_unique_skills_and_positive_rate(changes):
    profile = {**minimal(), **changes}
    for validate in [lambda: ProfileUpdate(expectedRevision=None, profile=profile),
                     lambda: GuestAnalysisStart(mode='guest', profile=profile, vacancy=DATA['vacancy'], locale='en')]:
        with pytest.raises(ValidationError):
            validate()
    # Old data must still be readable.
    FreelancerProfile.model_validate(profile)


@pytest.mark.parametrize('level,confirmed', [(None, False), ('Basic', False), ('Advanced', True)])
@pytest.mark.parametrize('locale', ['en', 'ru'])
def test_b2_english_strength_requires_known_sufficient_level(level, confirmed, locale):
    value = input_value(profile={'englishLevel': level}, vacancy={'description': 'English B2 or higher is required for client calls.'}, locale=locale)
    assert ('english' in [fact.id for fact in build_strength_evidence(value)]) is confirmed


def test_unverified_requirement_keeps_score_and_requires_condition_for_important_go():
    from fitcheck_backend.analysis.normalize import normalize_analysis
    from fitcheck_backend.analysis.schemas import RawFitAnalysis
    value = input_value(profile={'englishLevel': None}, vacancy={'description': 'English B2 required for client calls.'})
    requirement = dict(field='englishLevel', requirement='English B2 for client calls', taskQuote='English B2 required for client calls.', important=True)
    payload = {**DATA['analysis'], 'score': 82, 'strengths': [], 'risks': ['English B2 needs verification'],
        'unverifiedRequirements': [requirement], 'fitCondition': {'clause': 'you confirm English B2 for client calls', 'riskIndex': 0}}
    result = normalize_analysis(RawFitAnalysis.model_validate(payload), [], value=value)
    assert result.score == 82 and result.status == 'GO'
    assert result.unverified_requirements[0].requirement == requirement['requirement']
    assert result.fit_condition == 'Suitable if you confirm English B2 for client calls'
    with pytest.raises(ValueError):
        normalize_analysis(RawFitAnalysis.model_validate({**payload, 'fitCondition': None}), [], value=value)
    for changed in [input_value(), input_value(profile={'englishLevel': None})]:
        with pytest.raises(ValueError):
            normalize_analysis(RawFitAnalysis.model_validate(payload), [], value=changed)


def test_optional_unknowns_and_requirements_are_included_in_independent_audit():
    import asyncio
    import json
    from llm_fakes import components
    from fitcheck_backend.llm.types import ProviderReply
    from fitcheck_backend.analysis.executor import AnalysisExecutor
    value = input_value(profile={'experienceYears': None, 'englishLevel': None, 'workFormats': []},
        vacancy={'description': 'English B2 required for client calls.'})
    item = dict(field='englishLevel', requirement='English B2 for client calls', taskQuote=value.vacancy.description, important=True)
    payload = {**DATA['analysis'], 'strengths': [], 'risks': ['English B2 needs verification'],
        'unverifiedRequirements': [item], 'fitCondition': {'clause': 'you confirm English B2', 'riskIndex': 0}}
    audit = dict(supported=True, unsupportedClaims=[], fitConditionSupported=True)
    gateway, context, _, adapter = components([ProviderReply(json.dumps(output), 12, 4, None, None) for output in [payload, audit]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert result.score == DATA['analysis']['score']
    audited = json.loads(adapter.calls[1]['messages'][-1]['content'])
    assert audited['profile']['experienceYears'] is None
    assert audited['report']['unverifiedRequirements'] == [item]
    assert audited['report']['fitConditionRisk'] == payload['risks'][0]


def test_no_optional_field_requirement_means_no_warning_or_score_adjustment():
    import asyncio
    import json
    from llm_fakes import components
    from fitcheck_backend.llm.types import ProviderReply
    from fitcheck_backend.analysis.executor import AnalysisExecutor
    value = input_value(profile={'experienceYears': None, 'englishLevel': None, 'workFormats': []},
        vacancy={'description': 'Build a React dashboard.'})

    payload = {**DATA['analysis'], 'strengths': [], 'risks': [], 'unverifiedRequirements': [], 'fitCondition': None}
    gateway, context, _, _ = components([ProviderReply(json.dumps(output), 12, 4, None, None)
        for output in [payload, dict(supported=True, unsupportedClaims=[])]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert result.score == DATA['analysis']['score']
    assert result.risks == [] and result.unverified_requirements == [] and result.fit_condition is None
