import asyncio
import json

import pytest
from pydantic import ValidationError
from analysis_fixtures import DATA, input_value
from llm_fakes import components
from fitcheck_backend.analysis.executor import AnalysisExecutor
from fitcheck_backend.analysis.english_audit import validate_english_strength
from fitcheck_backend.analysis.schemas import EnglishGroundingAudit, RawFitAnalysis
from fitcheck_backend.llm.types import ProviderReply


CASES = [
    ('Английский B2 обязателен и C1 для немецкого.', [('B2', True)], 4),
    ('English A2 reading and B2 speaking', [('A2', True), ('B2', True)], 4),
    ('Английский A2 для чтения и B2 устно', [('A2', True), ('B2', True)], 4),
    ('English B2 required, English C1 preferred', [('B2', True), ('C1', False)], 4),
    ('English C1 required, English B2 preferred', [('C1', True), ('B2', False)], 5),
]


@pytest.mark.parametrize('description,levels,minimum', CASES)
@pytest.mark.parametrize('profile,rank', [('Basic', 2), ('Upper Intermediate', 4), ('Advanced', 5)])
def test_structured_audit_controls_publication_without_grammar_parsing(description, levels, minimum, profile, rank, monkeypatch):
    # The production path must not consult the fallback parser at all.
    monkeypatch.setattr('fitcheck_backend.analysis.grounding.required_english_rank', lambda _: pytest.fail('heuristic parser called'))
    value = input_value(profile={'englishLevel': profile}, vacancy={'description': description})
    generated = {**DATA['analysis'], 'strengths': ['english']}
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level=level, required=required, taskQuote=description) for level, required in levels])
    outputs = [generated, audit]
    if rank < minimum:
        level = 'B2' if minimum == 4 else 'C1'
        outputs += [{**generated, 'strengths': [], 'summary': f'English does not meet the required {level}.'}, audit]
    gateway, context, _, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in outputs])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert bool(result.strengths) is (rank >= minimum)
    assert len(adapter.calls) == (2 if rank >= minimum else 4)
    assert 'englishRequirements' in adapter.calls[1]['messages'][0]['content']
    assert 'englishRequirements' not in result.model_dump(mode='json')


def test_english_audit_schema_requires_an_explicit_complete_extraction():
    with pytest.raises(ValidationError):
        EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[]))


@pytest.mark.parametrize('proof', [
    dict(englishRequirementsComplete=False, englishRequirements=[]),
    dict(englishRequirementsComplete=True, englishRequirements=[]),
    dict(englishRequirementsComplete=True, englishRequirements=[dict(level='C2', required=True, taskQuote='English B2 required')]),
    dict(englishRequirementsComplete=True, englishRequirements=[dict(level='B2', required=True, taskQuote='Invented English B2')]),
])
def test_invalid_extraction_never_admits_an_english_strength(proof):
    value = input_value(vacancy={'description': 'English B2 required'})
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], **proof))
    with pytest.raises(ValueError):
        validate_english_strength(raw, audit, value)


def test_english_admission_combines_with_unknown_optional_requirement_audit():
    value = input_value(profile={'experienceYears': None}, vacancy={'description': 'English B2 required'})
    generated = {**DATA['analysis'], 'strengths': ['english']}
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='B2', required=True, taskQuote=value.vacancy.description)],
        unverifiedRequirements=[])
    gateway, context, _, _ = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [generated, audit]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert result.strength_evidence[0].id == 'english'
    assert result.unverified_requirements == []


@pytest.mark.parametrize('description', [
    'English B2 is required for client calls',
    'Communicate in English. German C1 is required.',
    'Communicate in English; no minimum level specified.',
])
def test_empty_extraction_cannot_publish_english_and_does_not_change_score(description):
    value = input_value(profile={'englishLevel': 'Basic'}, vacancy={'description': description})
    generated = {**DATA['analysis'], 'strengths': ['skill:0', 'english'], 'risks': []}
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True, englishRequirements=[])
    corrected = {**generated, 'strengths': ['skill:0']}
    corrected_audit = audit
    if description.startswith('English B2'):
        corrected['summary'] = 'English A2 is below the required B2.'
        corrected['breakdown'] = {**generated['breakdown'], 'english': 35}
        corrected_audit = {**audit, 'englishRequirements': [dict(level='B2', required=True, taskQuote=description)]}
    gateway, context, ledger, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None)
        for item in [generated, audit, corrected, corrected_audit]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert [fact.id for fact in result.strength_evidence] == ['skill:0']
    assert result.score == generated['score']
    assert result.status == 'GO'
    assert result.risks == []
    assert result.unverified_requirements == []
    assert len(adapter.calls) == 4
    assert [row['state'] for row in ledger.rows.values()] == ['failed', 'failed', 'succeeded', 'succeeded']


def test_repeated_empty_extraction_fails_closed():
    from fitcheck_backend.llm.errors import LlmError
    value = input_value(profile={'englishLevel': 'Basic'}, vacancy={'description': 'English B2 is required for client calls'})
    raw = {**DATA['analysis'], 'strengths': ['english']}
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True, englishRequirements=[])
    gateway, context, _, _ = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, audit, raw, audit]])
    with pytest.raises(LlmError) as error:
        asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert error.value.code == 'invalid_output'


@pytest.mark.parametrize('description,quote', [
    ('German A2 required. English B2 required.', 'German A2 required.'),
    ('Немецкий A2 обязателен. Английский B2 обязателен.', 'Немецкий A2 обязателен.'),
])
@pytest.mark.parametrize('repeat_invalid', [False, True])
def test_other_language_quote_cannot_confirm_english(description, quote, repeat_invalid):
    from fitcheck_backend.llm.errors import LlmError
    value = input_value(profile={'englishLevel': 'Basic'}, vacancy={'description': description})
    generated = {**DATA['analysis'], 'strengths': ['skill:0', 'english'], 'risks': []}
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='A2', required=True, taskQuote=quote)])
    corrected = {**generated, 'strengths': ['skill:0'], 'summary': 'English A2 is below the required B2.',
        'breakdown': {**generated['breakdown'], 'english': 35}}
    corrected_audit = {**audit, 'englishRequirements': [dict(level='B2', required=True, taskQuote=description.split('. ')[1])]}
    outputs = [generated, audit, generated if repeat_invalid else corrected,
        audit if repeat_invalid else corrected_audit]
    gateway, context, _, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in outputs])
    if repeat_invalid:
        with pytest.raises(LlmError) as error:
            asyncio.run(AnalysisExecutor(gateway).run(context, value))
        assert error.value.code == 'invalid_output'
    else:
        result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
        assert [fact.id for fact in result.strength_evidence] == ['skill:0']
        assert result.score == generated['score']
        assert result.risks == []
        assert result.unverified_requirements == []
    assert len(adapter.calls) == 4


@pytest.mark.parametrize('source', ['title', 'description', 'skills'])
@pytest.mark.parametrize('quote', ['english B2 required', 'АНГЛИЙСКИЙ B2 обязателен'])
@pytest.mark.parametrize('profile,allowed', [('Basic', False), ('Upper Intermediate', True), ('Advanced', True)])
def test_explicit_english_subject_evidence_from_each_source(source, quote, profile, allowed):
    value = input_value(profile={'englishLevel': profile}, vacancy={
        'description': 'German A2 required.', source: [quote] if source == 'skills' else quote})
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='B2', required=True, taskQuote=quote)]))
    if allowed:
        validate_english_strength(raw, audit, value)
    else:
        with pytest.raises(ValueError):
            validate_english_strength(raw, audit, value)


def test_bare_cefr_quote_cannot_borrow_english_subject_from_other_sources():
    value = input_value(vacancy={'title': 'English', 'description': 'B2 required'})
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='B2', required=True, taskQuote='B2 required')]))
    with pytest.raises(ValueError):
        validate_english_strength(raw, audit, value)


@pytest.mark.parametrize('profile,english_score', [('Basic', 100), ('Advanced', 0)])
@pytest.mark.parametrize('structured_proof', [False, True])
def test_english_comparison_cannot_be_bypassed_by_omitting_strength(profile, english_score, structured_proof):
    from fitcheck_backend.llm.errors import LlmError
    value = input_value(profile={'englishLevel': profile}, vacancy={'description': 'English B2 required'})
    raw = {**DATA['analysis'], 'strengths': [], 'summary': 'English A2 is below B2.' if profile == 'Basic' else 'English C1 meets B2.',
        'breakdown': {**DATA['analysis']['breakdown'], 'english': english_score}}
    audit = dict(supported=True, unsupportedClaims=[])
    if structured_proof:
        audit.update(englishRequirementsComplete=True,
            englishRequirements=[dict(level='B2', required=True, taskQuote='English B2 required')])
    outputs = [raw, audit, raw, audit] if structured_proof else [raw, audit, audit]
    gateway, context, _, _ = components([ProviderReply(json.dumps(item), 12, 4, None, None)
        for item in outputs])
    with pytest.raises(LlmError) as error:
        asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert error.value.code == 'invalid_output'


@pytest.mark.parametrize('profile,english_score,summary', [
    ('Basic', 35, 'English A2 is below the required B2.'),
    ('Advanced', 90, 'English C1 meets the required B2.'),
])
def test_english_comparison_audits_breakdown_and_visible_result_without_strength(profile, english_score, summary):
    value = input_value(profile={'englishLevel': profile}, vacancy={'description': 'English B2 required'})
    raw = {**DATA['analysis'], 'strengths': [], 'summary': summary,
        'breakdown': {**DATA['analysis']['breakdown'], 'english': english_score}}
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='B2', required=True, taskQuote='English B2 required')])
    gateway, context, _, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, audit]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert result.breakdown.english == english_score
    assert result.score == raw['score']
    assert result.summary == summary
    audit_input = json.loads(adapter.calls[1]['messages'][1]['content'])
    assert audit_input['report']['breakdown'] == raw['breakdown']
    assert 'englishRequirementsComplete' in adapter.calls[1]['messages'][0]['content']


@pytest.mark.parametrize('profile', ['Basic', 'Advanced'])
def test_english_comparison_requires_visible_explanation_without_strength(profile):
    from fitcheck_backend.llm.errors import LlmError
    value = input_value(profile={'englishLevel': profile}, vacancy={'description': 'English B2 required'})
    raw = {**DATA['analysis'], 'strengths': [], 'risks': []}
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='B2', required=True, taskQuote='English B2 required')])
    gateway, context, _, _ = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, audit, raw, audit]])
    with pytest.raises(LlmError) as error:
        asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert error.value.code == 'invalid_output'
