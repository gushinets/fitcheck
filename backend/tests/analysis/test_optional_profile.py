import pytest
from pydantic import ValidationError
from analysis_fixtures import DATA, input_value
from fitcheck_backend.contracts.domain import FreelancerProfile, AnalysisReadyProfile
from fitcheck_backend.contracts.resources import GuestAnalysisStart, ProfileUpdate
from fitcheck_backend.storage.payloads import encode_profile, decode_profile
from fitcheck_backend.analysis.grounding import build_strength_evidence
from analysis_audit_fixtures import audit_evidence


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
                     lambda: AnalysisReadyProfile.model_validate(profile)]:
        with pytest.raises(ValidationError):
            validate()
    # Old data must still be readable.
    FreelancerProfile.model_validate(profile)
    # The transport DTO must allow legacy replay; readiness is checked for new admission.
    GuestAnalysisStart(mode='guest', profile=profile, vacancy=DATA['vacancy'], locale='en')


@pytest.mark.parametrize('level,confirmed', [(None, False), ('Basic', False), ('Advanced', True)])
@pytest.mark.parametrize('locale', ['en', 'ru'])
def test_b2_english_strength_requires_known_sufficient_level(level, confirmed, locale):
    value = input_value(profile={'englishLevel': level}, vacancy={'description': 'English B2 or higher is required for client calls.'}, locale=locale)
    assert ('english' in [fact.id for fact in build_strength_evidence(value)]) is confirmed


@pytest.mark.parametrize('score,threshold', [(82, 70), (60, 50)])
def test_unverified_requirement_keeps_score_and_requires_condition_for_important_go(score, threshold):
    from dataclasses import replace
    from fitcheck_backend.analysis.normalize import normalize_analysis
    from fitcheck_backend.analysis.schemas import RawFitAnalysis
    value = input_value(profile={'englishLevel': None}, vacancy={'description': 'English B2 required for client calls.'})
    value = replace(value, verdict_threshold=threshold)
    requirement = dict(field='englishLevel', requirement='English B2 for client calls', taskQuote='English B2 required for client calls.', important=True)
    payload = {**DATA['analysis'], 'score': score, 'strengths': [], 'risks': ['English B2 needs verification'],
        'unverifiedRequirements': [requirement], 'fitCondition': {'clause': 'you confirm English B2 for client calls', 'riskIndex': 0}}
    result = normalize_analysis(RawFitAnalysis.model_validate(payload), [], value=value)
    assert result.score == score and result.status == 'GO'
    assert result.unverified_requirements[0].requirement == requirement['requirement']
    assert result.fit_condition == 'Suitable if you confirm English B2 for client calls'
    with pytest.raises(ValueError):
        normalize_analysis(RawFitAnalysis.model_validate({**payload, 'fitCondition': None}), [], value=value)
    for changed in [input_value(), input_value(profile={'englishLevel': None})]:
        with pytest.raises(ValueError):
            normalize_analysis(RawFitAnalysis.model_validate(payload), [], value=changed)


def test_optional_unknowns_and_requirements_are_included_in_independent_audit():
    from dataclasses import replace
    import asyncio
    import json
    from llm_fakes import components
    from fitcheck_backend.llm.types import ProviderReply
    from fitcheck_backend.analysis.executor import AnalysisExecutor
    value = input_value(profile={'experienceYears': None, 'englishLevel': None, 'workFormats': []},
        vacancy={'description': 'English B2 required for client calls.'})
    value = replace(value, verdict_threshold=50)
    item = dict(field='englishLevel', requirement='English B2 for client calls', taskQuote=value.vacancy.description, important=True)
    payload = {**DATA['analysis'], 'score': 60, 'strengths': [], 'risks': ['English B2 needs verification'],
        'unverifiedRequirements': [item], 'fitCondition': {'clause': 'you confirm English B2', 'riskIndex': 0}}
    audit = dict(supported=True, unsupportedClaims=[], fitConditionSupported=True, unverifiedRequirements=[{**item, "reportIndex": 0, "englishRequirementIndex": 0}], englishRequirementsComplete=True, englishRequirements=[dict(level='B2', required=True, taskQuote=value.vacancy.description)])
    audit = audit_evidence(value, audit)
    gateway, context, _, adapter = components([ProviderReply(json.dumps(output), 12, 4, None, None) for output in [payload, audit]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert (result.score, result.status, result.verdict_threshold) == (60, 'GO', 50)
    assert 'A score of 50 or higher means GO' in json.dumps(adapter.calls[0]['messages'])
    assert result.fit_condition == 'Suitable if you confirm English B2'
    audited = json.loads(adapter.calls[1]['messages'][-1]['content'])
    assert audited['verdictThreshold'] == 50
    assert audited['report']['status'] == 'GO'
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
        for output in [payload, dict(supported=True, unsupportedClaims=[], unverifiedRequirements=[], englishRequirementsComplete=True, englishRequirements=[])]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert result.score == DATA['analysis']['score']
    assert result.risks == [] and result.unverified_requirements == [] and result.fit_condition is None


@pytest.mark.parametrize('description', [
    'English B2 and German C1 are required.',
    'German C1 and English B2 are required.',
    'English B2 is required. German C1 is a plus.',
    'B2 English and C1 German required.',
    'Английский B2, немецкий C1.',
])
def test_english_requirement_is_not_the_level_of_another_language(description):
    value = input_value(profile={'englishLevel': 'Upper Intermediate'}, vacancy={'description': description})
    assert 'english' in [fact.id for fact in build_strength_evidence(value)]


def test_unknown_fields_require_an_explicit_independent_requirement_audit():
    import asyncio
    import json
    from llm_fakes import components
    from fitcheck_backend.llm.types import ProviderReply
    from fitcheck_backend.llm.errors import LlmError
    from fitcheck_backend.analysis.executor import AnalysisExecutor
    value = input_value(profile={'englishLevel': None}, vacancy={'description': 'English B2 required for client calls.'})
    payload = {**DATA['analysis'], 'strengths': [], 'risks': [], 'unverifiedRequirements': []}
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True, englishRequirements=[])
    gateway, context, _, _ = components([ProviderReply(json.dumps(output), 12, 4, None, None) for output in [payload, audit] * 2])
    with pytest.raises(LlmError) as error:
        asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert error.value.code == 'invalid_output'


def test_independent_audit_detects_omitted_requirement_and_importance_downgrade():
    from fitcheck_backend.analysis.normalize import validate_requirement_coverage
    from fitcheck_backend.analysis.schemas import RequirementGroundingAudit, RawFitAnalysis
    value = input_value(profile={'englishLevel': None}, vacancy={'description': 'English B2 required for client calls.'})
    item = dict(field='englishLevel', requirement='English B2 for client calls', taskQuote=value.vacancy.description, important=True)
    audit = RequirementGroundingAudit(supported=True, unsupportedClaims=[], unverifiedRequirements=[{**item, "reportIndex": 0}])
    base = {**DATA['analysis'], 'strengths': [], 'risks': ['English B2 is unverified'], 'fitCondition': {'clause': 'you confirm English B2', 'riskIndex': 0}}
    for items in [[], [{**item, 'important': False}]]:
        raw = RawFitAnalysis.model_validate({**base, 'unverifiedRequirements': items})
        with pytest.raises(ValueError):
            validate_requirement_coverage(raw, audit, value, [])
    corrected = RawFitAnalysis.model_validate({**base, 'unverifiedRequirements': [item]})
    validate_requirement_coverage(corrected, audit, value, [])


@pytest.mark.parametrize('description', ['English level: B2', 'Английский на уровне B2', 'B2+ English'])
def test_basic_english_is_not_a_strength_for_common_b2_formulations(description):
    value = input_value(profile={'englishLevel': 'Basic'}, vacancy={'description': description})
    assert 'english' not in [fact.id for fact in build_strength_evidence(value)]


def test_required_b2_is_distinct_from_preferred_c1():
    value = input_value(profile={'englishLevel': 'Upper Intermediate'}, vacancy={'description': 'English B2 required, English C1 preferred'})
    assert 'english' in [fact.id for fact in build_strength_evidence(value)]


def coverage_case(description, generated, checked):
    from fitcheck_backend.analysis.schemas import RequirementGroundingAudit, RawFitAnalysis
    value = input_value(profile={'englishLevel': None}, vacancy={'description': description})
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': [], 'risks': ['Verify English'],
        'fitCondition': {'clause': 'you confirm the English requirements', 'riskIndex': 0}, 'unverifiedRequirements': generated})
    audit = RequirementGroundingAudit(supported=True, unsupportedClaims=[], unverifiedRequirements=[{**item, "reportIndex": item.get("reportIndex", index)} for index, item in enumerate(checked)])
    return raw, audit, value


def test_one_report_item_cannot_cover_two_independent_audit_requirements():
    from fitcheck_backend.analysis.normalize import validate_requirement_coverage
    text = 'Minimum English B2 for client calls. English C1 for presentations.'
    item = dict(field='englishLevel', requirement='English B2 for calls', taskQuote=text, important=True)
    checked = [{**item, 'taskQuote': 'Minimum English B2 for client calls.'},
        {**item, 'requirement': 'English C1 for presentations', 'taskQuote': 'English C1 for presentations.'}]
    raw, audit, value = coverage_case(text, [item], checked)
    with pytest.raises(ValueError):
        validate_requirement_coverage(raw, audit, value, [])


def test_semantic_audit_match_does_not_depend_on_quote_boundaries():
    from fitcheck_backend.analysis.normalize import validate_requirement_coverage
    text = 'Minimum English B2 for client calls'
    item = dict(field='englishLevel', requirement='English B2 for calls', taskQuote='Minimum English B2', important=True)
    raw, audit, value = coverage_case(text, [item], [{**item, 'taskQuote': 'English B2 for client calls'}])
    validate_requirement_coverage(raw, audit, value, [])


def test_unverified_requirement_can_quote_task_skills():
    from fitcheck_backend.analysis.normalize import normalize_analysis
    from fitcheck_backend.analysis.schemas import RawFitAnalysis
    value = input_value(profile={'englishLevel': None}, vacancy={'description': 'Build a dashboard', 'skills': ['English B2']})
    item = dict(field='englishLevel', requirement='English B2', taskQuote='English B2', important=False)
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': [], 'unverifiedRequirements': [item]})
    assert normalize_analysis(raw, [], value=value).unverified_requirements[0].task_quote == 'English B2'


@pytest.mark.parametrize('indices', [[0, 0], [0, None], [0, 3]])
def test_audit_matching_rejects_duplicate_missing_or_out_of_range_targets(indices):
    from fitcheck_backend.analysis.normalize import validate_requirement_coverage
    text = 'English B2 for calls. English C1 for presentations.'
    first = dict(field='englishLevel', requirement='English B2 for calls', taskQuote='English B2 for calls', important=True)
    second = {**first, 'requirement': 'English C1 for presentations', 'taskQuote': 'English C1 for presentations'}
    checked = [{**first, 'reportIndex': indices[0]}, {**second, 'reportIndex': indices[1]}]
    raw, audit, value = coverage_case(text, [first, second], checked)
    with pytest.raises(ValueError):
        validate_requirement_coverage(raw, audit, value, [])


def test_audit_can_match_requirements_in_a_different_order():
    from fitcheck_backend.analysis.normalize import validate_requirement_coverage
    text = 'English B2 for calls. English C1 for presentations.'
    first = dict(field='englishLevel', requirement='English B2 for calls', taskQuote='English B2 for calls', important=True)
    second = {**first, 'requirement': 'English C1 for presentations', 'taskQuote': 'English C1 for presentations'}
    raw, audit, value = coverage_case(text, [first, second], [{**second, 'reportIndex': 1}, {**first, 'reportIndex': 0}])
    validate_requirement_coverage(raw, audit, value, [])


def test_collapsed_requirements_are_regenerated_before_publication():
    import asyncio
    import json
    from llm_fakes import components
    from fitcheck_backend.llm.types import ProviderReply
    from fitcheck_backend.analysis.executor import AnalysisExecutor
    value = input_value(profile={'englishLevel': None}, vacancy={'description': 'English B2 for calls. English C1 for presentations.'})
    first = dict(field='englishLevel', requirement='English B2 for calls', taskQuote='English B2 for calls', important=True)
    second = {**first, 'requirement': 'English C1 for presentations', 'taskQuote': 'English C1 for presentations'}
    generated = {**DATA['analysis'], 'strengths': [], 'risks': ['Verify English'],
        'fitCondition': {'clause': 'you confirm B2 for calls and C1 for presentations', 'riskIndex': 0}, 'unverifiedRequirements': [first]}
    audit = dict(supported=True, unsupportedClaims=[], fitConditionSupported=True,
        unverifiedRequirements=[{**first, 'reportIndex': 0, 'englishRequirementIndex': 0}, {**second, 'reportIndex': 0, 'englishRequirementIndex': 1}], englishRequirementsComplete=True, englishRequirements=[dict(level='B2', required=True, taskQuote='English B2 for calls'), dict(level='C1', required=True, taskQuote='English C1 for presentations')])
    audit = audit_evidence(value, audit)
    corrected = {**generated, 'unverifiedRequirements': [first, second]}
    corrected_audit = {**audit, 'unverifiedRequirements': [{**first, 'reportIndex': 0, 'englishRequirementIndex': 0}, {**second, 'reportIndex': 1, 'englishRequirementIndex': 1}]}
    gateway, context, _, adapter = components([ProviderReply(json.dumps(output), 12, 4, None, None)
        for output in [generated, audit, corrected, corrected_audit]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert [item.requirement for item in result.unverified_requirements] == [first['requirement'], second['requirement']]
    assert len(adapter.calls) == 4
    assert 'reportIndex' not in json.dumps(result.model_dump(mode='json'))


def test_distinct_audit_indices_do_not_validate_duplicate_report_requirements():
    from fitcheck_backend.analysis.normalize import validate_requirement_coverage
    text = 'English B2 for calls. English C1 for presentations.'
    b2 = dict(field='englishLevel', requirement='English B2 for calls', taskQuote='English B2 for calls', important=True)
    c1 = {**b2, 'requirement': 'English C1 for presentations', 'taskQuote': 'English C1 for presentations'}
    raw, audit, value = coverage_case(text, [b2, b2], [{**b2, 'reportIndex': 0}, {**c1, 'reportIndex': 1}])
    with pytest.raises(ValueError):
        validate_requirement_coverage(raw, audit, value, [])


def test_publication_uses_independent_audit_requirements_instead_of_generator_paraphrases():
    import asyncio
    import json
    from llm_fakes import components
    from fitcheck_backend.llm.types import ProviderReply
    from fitcheck_backend.analysis.executor import AnalysisExecutor
    value = input_value(profile={'englishLevel': None}, vacancy={'description': 'English B2 for calls. English C1 for presentations.'})
    b2 = dict(field='englishLevel', requirement='English B2 for calls', taskQuote='English B2 for calls', important=True)
    paraphrase = {**b2, 'requirement': 'B2 English for client communication'}
    c1 = {**b2, 'requirement': 'English C1 for presentations', 'taskQuote': 'English C1 for presentations'}
    raw = {**DATA['analysis'], 'strengths': [], 'risks': ['Verify English'],
        'fitCondition': {'clause': 'you confirm B2 for calls and C1 for presentations', 'riskIndex': 0},
        'unverifiedRequirements': [b2, paraphrase]}
    audit = dict(supported=True, unsupportedClaims=[], fitConditionSupported=True,
        unverifiedRequirements=[{**b2, 'reportIndex': 0, 'englishRequirementIndex': 0}, {**c1, 'reportIndex': 1, 'englishRequirementIndex': 1}], englishRequirementsComplete=True, englishRequirements=[dict(level='B2', required=True, taskQuote='English B2 for calls'), dict(level='C1', required=True, taskQuote='English C1 for presentations')])
    audit = audit_evidence(value, audit)
    gateway, context, _, _ = components([ProviderReply(json.dumps(output), 12, 4, None, None) for output in [raw, audit]])
    report = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert [item.requirement for item in report.unverified_requirements] == [b2['requirement'], c1['requirement']]
    assert 'reportIndex' not in json.dumps(report.model_dump(mode='json'))


@pytest.mark.parametrize('locale,requirement', [('ru', 'Английский B2 для звонков'), ('en', 'English B2 for calls')])
def test_auditor_receives_explicit_output_locale(locale, requirement):
    import asyncio
    import json
    from llm_fakes import components
    from fitcheck_backend.llm.types import ProviderReply
    from fitcheck_backend.analysis.executor import AnalysisExecutor
    value = input_value(profile={'englishLevel': None}, vacancy={'description': 'English B2 required for calls.'}, locale=locale)
    item = dict(field='englishLevel', requirement=requirement, taskQuote=value.vacancy.description, important=True)
    raw = {**DATA['analysis'], 'strengths': [], 'risks': ['Verify B2'], 'fitCondition': {'clause': 'confirm B2', 'riskIndex': 0}, 'unverifiedRequirements': [item]}
    audit = dict(supported=True, unsupportedClaims=[], fitConditionSupported=True, unverifiedRequirements=[{**item, 'reportIndex': 0, 'englishRequirementIndex': 0}], englishRequirementsComplete=True, englishRequirements=[dict(level='B2', required=True, taskQuote=value.vacancy.description)])
    audit = audit_evidence(value, audit)
    gateway, context, _, adapter = components([ProviderReply(json.dumps(output), 12, 4, None, None) for output in [raw, audit]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    audit_input = json.loads(adapter.calls[1]['messages'][-1]['content'])
    assert audit_input['locale'] == locale
    assert 'locale' in adapter.calls[1]['messages'][0]['content']
    assert result.unverified_requirements[0].requirement == requirement
    assert result.unverified_requirements[0].task_quote == value.vacancy.description
