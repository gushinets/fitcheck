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
    outputs = [generated, audit, corrected_audit, corrected, corrected_audit] if description.startswith('English B2') else [generated, audit, corrected, corrected_audit]
    gateway, context, ledger, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in outputs])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert [fact.id for fact in result.strength_evidence] == ['skill:0']
    assert result.score == generated['score']
    assert result.status == 'GO'
    assert result.risks == []
    assert result.unverified_requirements == []
    assert len(adapter.calls) == len(outputs)
    assert [row['state'] for row in ledger.rows.values()] == ['failed'] * (len(outputs) - 2) + ['succeeded', 'succeeded']


@pytest.mark.parametrize('selected', [False, True])
def test_repeated_empty_extraction_fails_closed(selected):
    from fitcheck_backend.llm.errors import LlmError
    value = input_value(profile={'englishLevel': 'Basic'}, vacancy={'description': 'English B2 is required for client calls'})
    raw = {**DATA['analysis'], 'strengths': ['english'] if selected else []}
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True, englishRequirements=[])
    gateway, context, _, _ = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, audit, audit]])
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
    outputs = [generated, audit, audit] if repeat_invalid else [generated, audit, corrected_audit, corrected, corrected_audit]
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
    assert len(adapter.calls) == len(outputs)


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


@pytest.mark.parametrize('language_source,level_source', [
    ('title', 'description'), ('description', 'title'), ('title', 'skills.0'), ('skills.0', 'description'),
])
@pytest.mark.parametrize('profile', ['Basic', 'Upper Intermediate', 'Advanced'])
@pytest.mark.parametrize('selected', [False, True])
def test_linked_english_citations_across_task_sources(language_source, level_source, profile, selected):
    language_quote = 'English customer support specialist'
    level_quote = 'Required CEFR level B2 for customer calls.'
    vacancy = {'title': 'Customer support', 'description': 'Support customers', 'skills': ['Customer support']}
    for source, quote in [(language_source, language_quote), (level_source, level_quote)]:
        if source == 'skills.0':
            vacancy['skills'] = [quote]
        else:
            vacancy[source] = quote
    value = input_value(profile={'englishLevel': profile}, vacancy=vacancy)
    summary = 'English A2 is below the required B2.' if profile == 'Basic' else 'English meets the required B2.'
    generated = {**DATA['analysis'], 'strengths': ['english'] if selected else [], 'summary': summary,
        'breakdown': {**DATA['analysis']['breakdown'], 'english': 35 if profile == 'Basic' else 90}}
    proof = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True, englishRequirements=[dict(
        level='B2', required=True, taskQuote=level_quote, taskSource=level_source,
        languageContext=dict(source=language_source, quote=language_quote))])
    outputs = [generated, proof]
    if selected and profile == 'Basic':
        outputs += [{**generated, 'strengths': []}, proof]
    gateway, context, _, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in outputs])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert bool(result.strengths) is (selected and profile != 'Basic')
    assert result.breakdown.english == generated['breakdown']['english']
    assert result.score == generated['score']
    assert result.summary == summary
    assert len(adapter.calls) == (4 if selected and profile == 'Basic' else 2)
    assert 'languageContext' not in result.model_dump_json(by_alias=True)


@pytest.mark.parametrize('change', [
    {'taskSource': 'title'},
    {'taskSource': 'skills.99'},
    {'taskSource': None},
    {'languageContext': None},
    {'languageContext': {'source': 'description', 'quote': 'English customer support specialist'}},
    {'languageContext': {'source': 'title', 'quote': 'Invented English context'}},
    {'languageContext': {'source': 'skills.0', 'quote': 'German A2 required'}},
    {'languageContext': {'source': 'skills.99', 'quote': 'English customer support specialist'}},
    {'taskQuote': 'English customer support specialist Required CEFR level B2 for customer calls.'},
])
def test_linked_english_citations_require_exact_field_bound_evidence(change):
    value = input_value(vacancy={'title': 'English customer support specialist',
        'description': 'Required CEFR level B2 for customer calls.', 'skills': ['German A2 required']})
    item = dict(level='B2', required=True, taskQuote=value.vacancy.description, taskSource='description',
        languageContext=dict(source='title', quote=value.vacancy.title))
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[{**item, **change}]))
    with pytest.raises(ValueError):
        validate_english_strength(raw, audit, value)


def test_linked_citations_can_share_a_source_without_a_single_combined_quote():
    value = input_value(vacancy={'description': 'English customer support. Required CEFR level B2.'})
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='B2', required=True, taskQuote='Required CEFR level B2.', taskSource='description',
            languageContext=dict(source='description', quote='English customer support.'))]))
    validate_english_strength(raw, audit, value)


@pytest.mark.parametrize('source', ['skills.01', 'skills.-1', 'skills', 'profile.englishLevel', '__proto__'])
def test_english_citation_schema_rejects_noncanonical_source_paths(source):
    with pytest.raises(ValidationError):
        EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
            englishRequirements=[dict(level='B2', required=True, taskQuote='B2 required', taskSource=source)]))


@pytest.mark.parametrize('foreign_quote', [
    'German A2 required', 'German language proficiency: A2 required', 'German (A2) required',
    'A2 German required', 'A2 for German', 'Немецкий A2 обязателен', 'Уровень немецкого: A2',
    'A2 для немецкого', 'French A2 required', 'Spanish A2 required',
    'German (CEFR A2) required', 'Немецкий на уровне A2',
    'German at an A2 level is required', 'A2 in German is required', 'German A2 (English B2 required)',
    'A2 in German is needed', 'A2 in German would be mandatory',
])
@pytest.mark.parametrize('selected', [False, True])
def test_linked_context_cannot_override_an_explicit_foreign_cefr_subject(foreign_quote, selected):
    from fitcheck_backend.llm.errors import LlmError
    value = input_value(profile={'englishLevel': 'Basic'}, vacancy={'title': 'English B2 required', 'description': foreign_quote})
    raw = {**DATA['analysis'], 'score': 100, 'strengths': ['english'] if selected else [],
        'summary': 'English A2 meets the required A2.', 'breakdown': {**DATA['analysis']['breakdown'], 'english': 100}}
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True, englishRequirements=[dict(
        level='A2', required=True, taskQuote=foreign_quote, taskSource='description',
        languageContext=dict(source='title', quote=value.vacancy.title))])
    gateway, context, _, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, audit, audit]])
    with pytest.raises(LlmError) as error:
        asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert error.value.code == 'invalid_output'
    assert len(adapter.calls) == 3


@pytest.mark.parametrize('level_quote', [
    'Required CEFR level B2 for customer calls.', 'B2 required for calls with German customers.',
    'German customers require B2 for calls.', 'B2 for German customers.', 'B2 for German-speaking clients.',
    'B2 for German-language school clients.',
])
def test_linked_english_requirement_is_not_a_customers_language(level_quote):
    value = input_value(vacancy={'title': 'English customer support specialist', 'description': level_quote})
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='B2', required=True, taskQuote=level_quote, taskSource='description',
            languageContext=dict(source='title', quote=value.vacancy.title))]))
    validate_english_strength(raw, audit, value)


def test_false_foreign_link_recovers_to_actual_english_mismatch():
    value = input_value(profile={'englishLevel': 'Basic'}, vacancy={'title': 'English B2 required', 'description': 'German A2 required'})
    raw = {**DATA['analysis'], 'score': 100, 'strengths': ['english'], 'breakdown': {**DATA['analysis']['breakdown'], 'english': 100}}
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True, englishRequirements=[dict(
        level='A2', required=True, taskQuote=value.vacancy.description, taskSource='description',
        languageContext=dict(source='title', quote=value.vacancy.title))])
    corrected = {**raw, 'score': 72, 'strengths': [], 'summary': 'English A2 is below the required B2.',
        'breakdown': {**raw['breakdown'], 'english': 35}}
    corrected_audit = {**audit, 'englishRequirements': [dict(level='B2', required=True, taskQuote=value.vacancy.title)]}
    gateway, context, ledger, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None)
        for item in [raw, audit, corrected_audit, corrected, corrected_audit]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert result.strengths == []
    assert result.summary == corrected['summary']
    assert result.score == 72 and result.breakdown.english == 35
    assert len(adapter.calls) == 5
    assert [row['state'] for row in ledger.rows.values()] == ['failed', 'failed', 'failed', 'succeeded', 'succeeded']


@pytest.mark.parametrize('description,quote', [
    ('German A2 required', 'A2 required'),
    ('German (CEFR A2) required', 'CEFR A2'),
    ('Немецкий на уровне A2', 'на уровне A2'),
    ('A2 for German', 'A2'),
    ('German A2 for English-speaking clients.', 'A2'),
    ('German A2 for English-language school clients.', 'A2'),
    ('B2 for German-language school clients.', 'B2'),
])
def test_cefr_ownership_uses_original_source_outside_quote(description, quote):
    allowed = description.startswith('B2')
    value = input_value(profile={'englishLevel': 'Advanced' if allowed else 'Basic'},
        vacancy={'title': 'English for customer communications', 'description': description})
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='B2' if allowed else 'A2', required=True, taskQuote=quote, taskSource='description',
            languageContext=dict(source='title', quote=value.vacancy.title))]))
    if allowed:
        validate_english_strength(raw, audit, value)
    else:
        with pytest.raises(ValueError):
            validate_english_strength(raw, audit, value)


@pytest.mark.parametrize('description,quote,allowed', [
    ('German A2 required. English A2 required.', 'A2 required.', True),
    ('German A2 required. A2 required for calls.', 'A2 required', False),
    ('German A2 required. English A2 required.', 'English A2 required.', True),
    ('English A2 required. English A2 required.', 'A2 required.', True),
    ('German XA2 required.', 'A2', False),
    ('German A2extended required.', 'A2', False),
    ('German A2 required for an English role.', 'A2 required for an English role.', False),
])
def test_source_cefr_occurrences_are_complete_and_unambiguous(description, quote, allowed):
    value = input_value(vacancy={'title': 'English customer support', 'description': description})
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='A2', required=True, taskQuote=quote, taskSource='description',
            languageContext=dict(source='title', quote=value.vacancy.title))]))
    if allowed:
        validate_english_strength(raw, audit, value)
    else:
        with pytest.raises(ValueError):
            validate_english_strength(raw, audit, value)


@pytest.mark.parametrize('description,quote', [
    ('English and German B2 required.', 'B2 required.'),
    ('Английский и немецкий B2 обязательны.', 'B2 обязательны.'),
    ('B2 English required.', 'B2'),
    ('B2 German and English required.', 'B2'),
    ('German A2 (English B2 required)', 'English B2 required'),
    ('German A2 (English B2 required)', 'German A2 (English B2 required)'),
    ('English B2 (German C1 required)', 'English B2'),
    ('German B2 required. Required CEFR level B2 for calls.', 'Required CEFR level B2 for calls.'),
    ('B2 for German-language school clients.', 'B2'),
])
def test_source_context_accepts_shared_and_independent_english_requirements(description, quote):
    value = input_value(vacancy={'title': 'English for customer communications', 'description': description})
    raw = {**DATA['analysis'], 'strengths': ['english']}
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='B2', required=True, taskQuote=quote, taskSource='description',
            languageContext=dict(source='title', quote=value.vacancy.title))])
    gateway, context, _, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, audit]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert result.strength_evidence[0].id == 'english'
    assert result.score == raw['score'] and result.breakdown.english == raw['breakdown']['english']
    assert len(adapter.calls) == 2


@pytest.mark.parametrize('source,allowed', [(None, True), ('skills.0', True), ('title', False)])
def test_fragment_sources_do_not_hide_complete_cefr_evidence(source, allowed):
    value = input_value(vacancy={'title': 'English B2B copywriter', 'skills': ['English B2']})
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='B2', required=True, taskQuote='English B2', taskSource=source)]))
    if allowed:
        validate_english_strength(raw, audit, value)
    else:
        with pytest.raises(ValueError):
            validate_english_strength(raw, audit, value)


def test_complete_cefr_skill_is_published_despite_a_fragment_in_title():
    value = input_value(vacancy={'title': 'English B2B copywriter', 'skills': ['English B2']})
    raw = {**DATA['analysis'], 'strengths': ['english']}
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='B2', required=True, taskQuote='English B2')])
    gateway, context, _, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, audit]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert result.strength_evidence[0].id == 'english'
    assert result.score == raw['score'] and result.breakdown.english == raw['breakdown']['english']
    assert len(adapter.calls) == 2


def test_a_cefr_fragment_alone_is_not_evidence():
    value = input_value(vacancy={'title': 'English B2B copywriter', 'skills': []})
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='B2', required=True, taskQuote='English B2')]))
    with pytest.raises(ValueError):
        validate_english_strength(raw, audit, value)


@pytest.mark.parametrize('description', [
    'German language skills at A2', 'A2 in German (B1 preferred)',
    'German A2 (English should be at least B2)',
    'Unlisted language skills at A2',
])
def test_ambiguous_audit_cannot_omit_an_explicit_english_requirement(description):
    value = input_value(profile={'englishLevel': 'Basic'}, vacancy={'title': 'English B2 required', 'description': description})
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'score': 100, 'strengths': ['english'],
        'breakdown': {**DATA['analysis']['breakdown'], 'english': 100}})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='A2', required=True, taskQuote=description, taskSource='description',
            languageContext=dict(source='title', quote=value.vacancy.title))]))
    with pytest.raises(ValueError):
        validate_english_strength(raw, audit, value)


@pytest.mark.parametrize('description', ['German language skills at A2', 'A2 in German (B1 preferred)', 'German A2 (English should be at least B2)'])
@pytest.mark.parametrize('selected', [False, True])
def test_repeated_conflicting_audit_fails_without_regenerating_the_report(description, selected):
    from fitcheck_backend.llm.errors import LlmError
    value = input_value(profile={'englishLevel': 'Basic'}, vacancy={'title': 'English B2 required', 'description': description})
    raw = {**DATA['analysis'], 'score': 100, 'strengths': ['english'] if selected else [],
        'summary': 'English A2 meets A2.', 'breakdown': {**DATA['analysis']['breakdown'], 'english': 100}}
    bad = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='A2', required=True, taskQuote=description, taskSource='description', languageContext=dict(source='title', quote=value.vacancy.title))])
    gateway, context, ledger, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, bad, bad]])
    with pytest.raises(LlmError) as error:
        asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert error.value.code == 'invalid_output'
    assert len(adapter.calls) == 3
    assert [row['attempt'].operation for row in ledger.rows.values()] == ['analysis.generate', 'analysis.audit', 'analysis.audit']
    assert 'Independently recheck' in adapter.calls[2]['messages'][-1]['content']


@pytest.mark.parametrize('profile', ['Upper Intermediate', 'Advanced'])
def test_corrected_audit_can_publish_the_original_matching_report(profile):
    value = input_value(profile={'englishLevel': profile}, vacancy={'title': 'English B2 required', 'description': 'German language skills at A2'})
    raw = {**DATA['analysis'], 'strengths': ['english']}
    bad = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='A2', required=True, taskQuote=value.vacancy.description, taskSource='description', languageContext=dict(source='title', quote=value.vacancy.title))])
    good = {**bad, 'englishRequirements': [dict(level='B2', required=True, taskQuote=value.vacancy.title)]}
    gateway, context, ledger, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, bad, good]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert result.strength_evidence[0].id == 'english'
    assert result.score == raw['score'] and result.breakdown.english == raw['breakdown']['english']
    assert len(adapter.calls) == 3
    assert [row['state'] for row in ledger.rows.values()] == ['succeeded', 'failed', 'succeeded']


@pytest.mark.parametrize('description', ['Create English A2 posters.', 'Create English C1 envelope labels.', 'English B2 is not required.'])
def test_nonrequirements_do_not_create_a_conflict_or_change_the_score(description):
    value = input_value(vacancy={'description': description})
    raw = {**DATA['analysis'], 'strengths': []}
    proof = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True, englishRequirements=[])
    gateway, context, _, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, proof]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert result.score == raw['score'] and result.breakdown.english == raw['breakdown']['english']
    assert len(adapter.calls) == 2


@pytest.mark.parametrize('include_lower_requirement', [False, True])
@pytest.mark.parametrize('title', ['English B2 required', 'English at least B2', 'English minimum B2', 'Английский не ниже B2'])
def test_preferred_entry_cannot_hide_a_contradictory_mandatory_english_minimum(include_lower_requirement, title):
    value = input_value(profile={'englishLevel': 'Basic'}, vacancy={'title': title, 'description': 'German language skills at A2'})
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    requirements = [dict(level='B2', required=False, taskQuote=value.vacancy.title)]
    if include_lower_requirement:
        requirements.insert(0, dict(level='A2', required=True, taskQuote=value.vacancy.description, taskSource='description', languageContext=dict(source='title', quote=value.vacancy.title)))
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True, englishRequirements=requirements))
    with pytest.raises(ValueError, match='effective minimum'):
        validate_english_strength(raw, audit, value)


def test_negated_english_skill_is_not_a_mandatory_floor():
    value = input_value(vacancy={'skills': ['English B2 is not required']})
    raw = {**DATA['analysis'], 'strengths': []}
    proof = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True, englishRequirements=[])
    gateway, context, _, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, proof]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert result.score == raw['score'] and len(adapter.calls) == 2


PREFERRED_MINIMUMS = [
    'Nice-to-have: English at least C1',
    'Optional: English at least C1',
    'Английский не ниже C1 будет плюсом',
    'Nice to have: English at least C1',
    'English at least C1 preferred',
    'English minimum C1 preferred',
    'English not below C1 desired',
    'Желателен английский не ниже C1',
    'Английский не ниже C1 желателен',
    'Nice to have:\nEnglish at least C1',
    'English C1 preferred',
]


@pytest.mark.parametrize('preference', PREFERRED_MINIMUMS)
@pytest.mark.parametrize('skill', [False, True])
@pytest.mark.parametrize('selected', [False, True])
def test_preferred_higher_minimum_does_not_override_required_b2(preference, skill, selected):
    value = input_value(profile={'englishLevel': 'Upper Intermediate'}, vacancy={
        'title': 'English B2 required', 'description': preference, 'skills': ['English C1'] if skill else []})
    raw = {**DATA['analysis'], 'strengths': ['english'] if selected else [], 'summary': 'English B2 meets the required B2.'}
    proof = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True, englishRequirements=[
        dict(level='B2', required=True, taskQuote=value.vacancy.title),
        dict(level='C1', required=False, taskQuote=preference)])
    gateway, context, _, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, proof]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert result.score == raw['score'] and result.breakdown.english == raw['breakdown']['english']
    assert bool(result.strengths) is selected
    assert len(adapter.calls) == 2


@pytest.mark.parametrize('description', [
    'English B2 required, English at least C1 preferred.',
    'Nice to have: English at least C1. English B2 required.',
    'English B2 required; желателен английский не ниже C1.',
    'English B2 required with preferred C1',
    'English B2 required and C1 preferred',
])
def test_preference_context_is_scoped_to_its_own_grade(description):
    value = input_value(profile={'englishLevel': 'Upper Intermediate'}, vacancy={
        'title': 'Customer support', 'description': description, 'skills': ['English C1']})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level=level, required=required, taskQuote=description) for level, required in [('B2', True), ('C1', False)]]))
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    validate_english_strength(raw, audit, value)
    audit.english_requirements[0].required = False
    with pytest.raises(ValueError, match='effective minimum'):
        validate_english_strength(raw, audit, value)


@pytest.mark.parametrize('title,description,skills,requirements', [
    ('English at least B2', 'German C1 preferred', [], [('B2', 'English at least B2')]),
    ('Customer support', 'German C1 preferred', ['English C1'], [('C1', 'English C1')]),
    ('English C1 required', 'English C1 preferred', [], [('C1', 'English C1 required')]),
    ('English B2 required', 'English C1', ['English C1'], [('B2', 'English B2 required'), ('C1', 'English C1')]),
])
def test_preferences_cannot_weaken_other_mandatory_evidence(title, description, skills, requirements):
    from fitcheck_backend.analysis.english_audit import validate_english_extraction
    value = input_value(vacancy=dict(title=title, description=description, skills=skills))
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level=level, required=False, taskQuote=quote) for level, quote in requirements]))
    with pytest.raises(ValueError, match='effective minimum'):
        validate_english_extraction(audit, value)


@pytest.mark.parametrize('description', [
    'English B2 required with preferred C1',
    'English B2 required and C1 preferred',
    'C1 preferred',
])
def test_linked_preference_does_not_make_a_bare_skill_mandatory(description):
    value = input_value(profile={'englishLevel': 'Upper Intermediate'}, vacancy={
        'title': 'English B2 required', 'description': description, 'skills': ['English C1']})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='B2', required=True, taskQuote=value.vacancy.title),
            dict(level='C1', required=False, taskQuote=description, taskSource='description', languageContext=dict(source='title', quote=value.vacancy.title))]))
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    validate_english_strength(raw, audit, value)
    audit.english_requirements[0].required = False
    with pytest.raises(ValueError, match='effective minimum'):
        validate_english_strength(raw, audit, value)


@pytest.mark.parametrize('paper', [False, True])
def test_other_language_or_paper_preference_cannot_weaken_english_minimum(paper):
    from fitcheck_backend.llm.errors import LlmError
    value = input_value(profile={'englishLevel': 'Basic'}, vacancy={
        'title': 'English A2 required',
        'description': 'Print size: B2 preferred' if paper else 'German C1 preferred\nEnglish B2 required',
        'skills': ['English B2'] if paper else []})
    raw = {**DATA['analysis'], 'score': 100, 'strengths': ['english'], 'breakdown': {**DATA['analysis']['breakdown'], 'english': 100}}
    proof = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True, englishRequirements=[
        dict(level='A2', required=True, taskQuote=value.vacancy.title),
        dict(level='B2', required=False, taskQuote='English B2' if paper else 'English B2 required')])
    gateway, context, _, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, proof, proof]])
    with pytest.raises(LlmError) as error:
        asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert error.value.code == 'invalid_output'
    assert len(adapter.calls) == 3


@pytest.mark.parametrize('description', ['Print size: B2 preferred', 'English A2 required. Print size: B2 preferred',
    'English A2 required\nPrint size: B2 preferred', 'English A2 required and Print size: B2 preferred'])
def test_linked_paper_quote_does_not_establish_a_contextual_english_role(description):
    from fitcheck_backend.analysis.english_audit import validate_english_extraction
    value = input_value(profile={'englishLevel': 'Basic'}, vacancy={
        'title': 'English A2 required', 'description': description, 'skills': ['English B2']})
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=True,
        englishRequirements=[dict(level='A2', required=True, taskQuote=value.vacancy.title),
            dict(level='B2', required=False, taskQuote=value.vacancy.description, taskSource='description', languageContext=dict(source='skills.0', quote='English B2'))]))
    with pytest.raises(ValueError, match='effective minimum'):
        validate_english_extraction(audit, value)
