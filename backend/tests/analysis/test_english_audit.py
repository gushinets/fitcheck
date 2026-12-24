"""Deterministic contract tests, plus bounded generator/auditor protocol tests.

Every pre-refactor source scenario and prepared response from this file is kept
in english-audit-evaluation-legacy.json, with an explicit semantic reference.
"""
import asyncio
import json
from copy import deepcopy

import pytest
from pydantic import ValidationError
from analysis_fixtures import DATA, input_value
from analysis_audit_fixtures import audit_evidence
from llm_fakes import components
from fitcheck_backend.analysis.english_audit import validate_english_extraction, validate_english_strength
from fitcheck_backend.analysis.executor import AnalysisExecutor
from fitcheck_backend.analysis.schemas import EnglishGroundingAudit, CompleteGroundingAudit, RawFitAnalysis
from fitcheck_backend.llm.errors import LlmError
from fitcheck_backend.llm.types import ProviderReply


def proof(value, *, complete=True, requirements=None, **changes):
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=complete,
        englishRequirements=requirements if requirements is not None else [dict(level='B2', required=True, taskQuote=value.vacancy.description)])
    if value.profile.english_level is None and audit['englishRequirements']:
        audit['unverifiedRequirements'] = [dict(field='englishLevel', requirement='English B2', taskQuote=value.vacancy.description, important=False, reportIndex=0, englishRequirementIndex=0)]
    return audit_evidence(value, {**audit, **changes})


def raw(**changes):
    return {**DATA['analysis'], 'strengths': ['english'], **changes}


def model(audit):
    return (CompleteGroundingAudit if 'unverifiedRequirements' in audit else EnglishGroundingAudit).model_validate(audit)


def run(value, outputs):
    gateway, context, ledger, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in outputs])
    return asyncio.run(AnalysisExecutor(gateway).run(context, value)), ledger, adapter


@pytest.mark.parametrize('profile,rank', [('Basic', 2), ('Intermediate', 3), ('Upper Intermediate', 4), ('Advanced', 5), ('Fluent', 6)])
@pytest.mark.parametrize('level,rank_required', [('A1', 1), ('A2', 2), ('B1', 3), ('B2', 4), ('C1', 5), ('C2', 6)])
def test_all_profile_levels_compare_to_verified_cefr(profile, rank, level, rank_required):
    value = input_value(profile={'englishLevel': profile}, vacancy={'description': f'English {level}'})
    audit = model(proof(value, requirements=[dict(level=level, required=True, taskQuote=value.vacancy.description)]))
    if rank >= rank_required:
        validate_english_strength(RawFitAnalysis.model_validate(raw()), audit, value)
    else:
        with pytest.raises(ValueError):
            validate_english_strength(RawFitAnalysis.model_validate(raw()), audit, value)


@pytest.mark.parametrize('selected', [False, True])
@pytest.mark.parametrize('profile,english_score', [('Basic', 100), ('Advanced', 0)])
def test_numeric_contradictions_are_rejected_independently_of_strength(selected, profile, english_score):
    value = input_value(profile={'englishLevel': profile}, vacancy={'description': 'English B2 required'})
    report = RawFitAnalysis.model_validate(raw(strengths=['english'] if selected else [], breakdown={**DATA['analysis']['breakdown'], 'english': english_score}))
    with pytest.raises(ValueError):
        validate_english_strength(report, model(proof(value)), value)


@pytest.mark.parametrize('selected', [False, True])
def test_unknown_profile_is_never_an_automatic_mismatch_or_confirmed_match(selected):
    value = input_value(profile={'englishLevel': None}, vacancy={'description': 'English B2 required'})
    report = RawFitAnalysis.model_validate(raw(score=100, strengths=['english'] if selected else [], breakdown={**DATA['analysis']['breakdown'], 'english': 100}))
    if selected:
        with pytest.raises(ValueError):
            validate_english_strength(report, model(proof(value)), value)
    else:
        validate_english_strength(report, model(proof(value)), value)


@pytest.mark.parametrize('selected', [False, True])
@pytest.mark.parametrize('english_score', [0, 100])
def test_empty_extraction_is_not_a_zero_threshold_or_score_penalty(selected, english_score):
    value = input_value()
    report = RawFitAnalysis.model_validate(raw(strengths=['english'] if selected else [], breakdown={**DATA['analysis']['breakdown'], 'english': english_score}))
    audit = model(proof(value, requirements=[]))
    if selected:
        with pytest.raises(ValueError):
            validate_english_strength(report, audit, value)
    else:
        validate_english_strength(report, audit, value)


@pytest.mark.parametrize('change', [
    dict(taskSource='title'), dict(taskSource='skills.99'), dict(taskSource=None), dict(languageContext=None),
    dict(languageContext=dict(source='title', quote='invented')), dict(languageContext=dict(source='skills.99', quote='English')),
    dict(taskQuote='Invented English B2'), dict(level='C1'), dict(level='B2B'), dict(required='true'),
])
def test_bad_sources_tokens_types_and_links_fail_closed(change):
    value = input_value(vacancy={'title': 'Customer support', 'description': 'English B2 required'})
    audit = proof(value)
    audit['englishRequirements'][0].update(change)
    with pytest.raises(ValueError):
        validate_english_extraction(model(audit), value)


@pytest.mark.parametrize('source', ['skills.01', 'skills.-1', 'skills', 'profile.englishLevel', '__proto__'])
def test_noncanonical_source_paths_are_not_coerced(source):
    value = input_value(vacancy={'description': 'English B2 required'})
    audit = proof(value)
    audit['englishRequirements'][0]['taskSource'] = source
    with pytest.raises(ValidationError) as error:
        model(audit)
    assert any('taskSource' in item['loc'] for item in error.value.errors())


def test_supported_true_alone_is_not_structured_evidence():
    with pytest.raises(ValidationError):
        model(dict(supported=True, unsupportedClaims=[]))


def test_duplicate_evidence_is_rejected_but_distinct_modalities_are_preserved():
    value = input_value(vacancy={'description': 'English B2 for reading. English B2 for calls.'})
    audit = proof(value, requirements=[dict(level='B2', required=True, taskQuote='English B2 for reading.'), dict(level='B2', required=True, taskQuote='English B2 for calls.')])
    validate_english_extraction(model(audit), value)
    audit['englishRequirements'].append(deepcopy(audit['englishRequirements'][0]))
    with pytest.raises(ValueError, match='Duplicate'):
        validate_english_extraction(model(audit), value)


@pytest.mark.parametrize('source,allowed', [('title', False), ('skills.0', True)])
def test_complete_source_tokens_exclude_b2b_even_with_literal_quote(source, allowed):
    value = input_value(vacancy={'title': 'English B2B copywriter', 'description': 'Copywriting', 'skills': ['English B2']})
    audit = proof(value, requirements=[dict(level='B2', required=True, taskQuote='English B2', taskSource=source, languageContext=dict(source='skills.0', quote='English B2'))])
    if allowed:
        validate_english_extraction(model(audit), value)
    else:
        with pytest.raises(ValueError):
            validate_english_extraction(model(audit), value)


@pytest.mark.parametrize('broken', ['quote', 'context', 'complete', 'schema'])
def test_audit_correction_keeps_original_report_and_default_call_budget(broken):
    value = input_value(vacancy={'description': 'English B2 required'})
    good = proof(value)
    bad = deepcopy(good)
    if broken == 'quote': bad['englishRequirements'][0]['taskQuote'] = 'Invented B2'
    elif broken == 'context': bad['englishRequirements'][0].pop('languageContext')
    elif broken == 'complete': bad['englishRequirementsComplete'] = False
    else: bad.pop('englishRequirements')
    result, ledger, adapter = run(value, [raw(), bad, good])
    assert result.score == DATA['analysis']['score']
    assert result.strength_evidence[0].task_fields == ['description']
    assert len(adapter.calls) == 3
    assert [row['attempt'].operation for row in ledger.rows.values()] == ['analysis.generate', 'analysis.audit', 'analysis.audit']
    assert [row['state'] for row in ledger.rows.values()] == ['succeeded', 'failed', 'succeeded']


@pytest.mark.parametrize('selected', [False, True])
def test_repeated_incomplete_audit_fails_after_one_bounded_recheck(selected):
    value = input_value(vacancy={'description': 'English B2 required'})
    bad = proof(value, complete=False)
    gateway, context, _, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw(strengths=['english'] if selected else []), bad, bad]])
    with pytest.raises(LlmError) as error:
        asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert error.value.code == 'invalid_output'
    assert len(adapter.calls) == 3


def test_semantic_rejection_is_the_independent_auditors_decision():
    value = input_value(vacancy={'description': 'English B2 required'})
    invented = raw(summary='Your German C1 is confirmed.')
    rejected = proof(value, supported=False, unsupportedClaims=['German C1 is not in this profile.'])
    corrected = raw(summary='Your English meets B2.')
    result, _, adapter = run(value, [invented, rejected, corrected, proof(value)])
    assert result.summary == corrected['summary']
    assert len(adapter.calls) == 4
    payload = json.loads(adapter.calls[1]['messages'][-1]['content'])
    assert 'breakdown' in payload['report'] and payload['locale'] == value.locale


@pytest.mark.parametrize('locale', ['en', 'ru'])
def test_all_optional_fields_unknown_keep_score_and_concrete_conditional_go(locale):
    quote = 'English B2 required' if locale == 'en' else 'Английский B2 обязателен'
    value = input_value(profile={'experienceYears': None, 'englishLevel': None, 'workFormats': []}, vacancy={'description': quote, 'experienceLevel': 'No experience requirement'}, locale=locale)
    item = dict(field='englishLevel', requirement=quote, taskQuote=quote, important=True)
    clause = 'you verify English B2' if locale == 'en' else 'вы подтвердите английский B2'
    generated = raw(score=82, strengths=[], risks=[quote + ' needs verification'], unverifiedRequirements=[item], fitCondition=dict(clause=clause, riskIndex=0))
    audit = proof(value, unverifiedRequirements=[{**item, 'reportIndex': 0, 'englishRequirementIndex': 0}], fitConditionSupported=True)
    result, _, adapter = run(value, [generated, audit])
    assert result.score == 82 and result.unverified_requirements[0].task_quote == quote
    assert result.fit_condition.startswith('Suitable if ' if locale == 'en' else 'Подходит, если ')
    assert len(adapter.calls) == 2


def test_unknown_english_cannot_silently_drop_a_structurally_confirmed_requirement():
    value = input_value(profile={'englishLevel': None}, vacancy={'description': 'English B2 required'})
    audit = proof(value, unverifiedRequirements=[])
    with pytest.raises(ValueError, match='unverifiedRequirements'):
        validate_english_extraction(model(audit), value)


def test_audited_production_never_invokes_the_legacy_language_parser(monkeypatch):
    monkeypatch.setattr('fitcheck_backend.analysis.grounding.required_english_rank', lambda _: pytest.fail('legacy parser called'))
    value = input_value(vacancy={'description': 'English B2 required'})
    result, _, adapter = run(value, [raw(), proof(value)])
    assert result.strength_evidence[0].id == 'english' and len(adapter.calls) == 2


@pytest.mark.parametrize('job,requirements,expected', [
    ({'title': 'Build dashboard', 'description': 'English B2 required', 'skills': ['Python']},
        [dict(level='B2', required=True, taskQuote='English B2 required', taskSource='description', languageContext=dict(source='description', quote='English B2 required'))],
        ['description']),
    ({'title': 'English customer support', 'description': 'CEFR B2 required', 'skills': ['Python']},
        [dict(level='B2', required=True, taskQuote='CEFR B2 required', taskSource='description', languageContext=dict(source='title', quote='English customer support'))],
        ['description', 'title']),
    ({'title': 'Build dashboard', 'description': 'English B2 required', 'skills': ['Python', 'English C1 preferred']},
        [dict(level='B2', required=True, taskQuote='English B2 required', taskSource='description', languageContext=dict(source='description', quote='English B2 required')),
         dict(level='C1', required=False, taskQuote='English C1 preferred', taskSource='skills.1', languageContext=dict(source='skills.1', quote='English C1 preferred'))],
        ['description', 'skills.1']),
])
def test_published_english_sources_come_only_from_successful_audit(job, requirements, expected):
    value = input_value(profile={'englishLevel': 'Advanced'}, vacancy=job)
    generated = raw()
    result, _, adapter = run(value, [generated, proof(value, requirements=requirements)])
    assert result.strength_evidence[0].task_fields == expected
    assert result.score == generated['score'] and len(adapter.calls) == 2


def test_english_source_publication_preserves_other_strength_evidence():
    value = input_value(vacancy={'title': 'Build dashboard', 'description': 'English B2 required', 'skills': ['React']})
    result, _, _ = run(value, [raw(strengths=['english', 'skill:0']), proof(value)])
    assert [(fact.id, fact.task_fields) for fact in result.strength_evidence] == [('english', ['description']), ('skill:0', ['skills'])]


@pytest.mark.parametrize('profile,expected', [('Upper Intermediate', ['description']), ('Advanced', ['description', 'skills.1'])])
def test_english_strength_sources_exclude_unmet_preferences(profile, expected):
    value = input_value(profile={'englishLevel': profile}, vacancy={'title': 'Build dashboard', 'description': 'English B2 required', 'skills': ['Python', 'English C1 preferred']})
    requirements = [dict(level='B2', required=True, taskQuote='English B2 required', taskSource='description', languageContext=dict(source='description', quote='English B2 required')),
        dict(level='C1', required=False, taskQuote='English C1 preferred', taskSource='skills.1', languageContext=dict(source='skills.1', quote='English C1 preferred'))]
    result, _, adapter = run(value, [raw(), proof(value, requirements=requirements)])
    assert result.strength_evidence[0].task_fields == expected
    assert len(adapter.calls) == 2


def unknown_english_pair(quotes=None, levels=None):
    quotes = quotes or ['English B2 for calls', 'English C1 for presentations']
    levels = levels or ['B2', 'C1']
    value = input_value(profile={'englishLevel': None}, vacancy={'description': '. '.join(quotes) + '.'})
    items = [dict(field='englishLevel', requirement=quote, taskQuote=quote, important=True) for quote in quotes]
    requirements = [dict(level=level, required=True, taskQuote=quote, taskSource='description', languageContext=dict(source='description', quote=quote)) for level, quote in zip(levels, quotes)]
    audit = proof(value, requirements=requirements, fitConditionSupported=True,
        unverifiedRequirements=[{**item, 'reportIndex': index, 'englishRequirementIndex': index} for index, item in enumerate(items)])
    generated = raw(strengths=[], risks=['Verify B2 and C1'], unverifiedRequirements=items,
        fitCondition=dict(clause='you confirm B2 for calls and C1 for presentations', riskIndex=0))
    return value, generated, audit


def test_english_inventory_cannot_be_covered_by_one_unverified_item():
    value, _, audit = unknown_english_pair()
    audit['unverifiedRequirements'].pop()
    audit['unverifiedRequirements'][0].pop('englishRequirementIndex')
    with pytest.raises(ValueError):
        validate_english_extraction(model(audit), value)


@pytest.mark.parametrize('bad', ['missing', 'null', 'duplicate', 'range', 'field', 'cefr', 'bool', 'negative'])
def test_english_requirement_links_reject_missing_duplicate_or_wrong_targets(bad):
    value, _, audit = unknown_english_pair()
    second = audit['unverifiedRequirements'][1]
    if bad == 'missing': second.pop('englishRequirementIndex')
    elif bad == 'null': second['englishRequirementIndex'] = None
    elif bad == 'duplicate': second['englishRequirementIndex'] = 0
    elif bad == 'range': second['englishRequirementIndex'] = 2
    elif bad == 'field': second['field'] = 'experienceYears'
    elif bad == 'cefr': second['taskQuote'] = audit['unverifiedRequirements'][0]['taskQuote']
    elif bad == 'bool': second['englishRequirementIndex'] = True
    else: second['englishRequirementIndex'] = -1
    with pytest.raises(ValueError):
        validate_english_extraction(model(audit), value)


def test_complete_english_links_publish_in_auditor_order_without_metadata():
    value, generated, audit = unknown_english_pair()
    audit['unverifiedRequirements'].reverse()
    result, _, adapter = run(value, [generated, audit])
    assert [item.requirement for item in result.unverified_requirements] == ['English C1 for presentations', 'English B2 for calls']
    assert result.score == generated['score'] and len(adapter.calls) == 2
    assert 'englishRequirementIndex' not in result.model_dump_json(by_alias=True)


def test_repeated_partial_english_inventory_fails_closed_after_audit_retry():
    value, generated, audit = unknown_english_pair()
    generated['unverifiedRequirements'].pop()
    generated['fitCondition']['clause'] = 'you confirm B2 for calls'
    audit['unverifiedRequirements'].pop()
    with pytest.raises(LlmError) as error:
        run(value, [generated, audit, audit])
    assert error.value.code == 'invalid_output'


def test_complete_audit_can_trigger_generation_correction_for_a_missing_report_item():
    value, generated, audit = unknown_english_pair()
    omitted = deepcopy(generated)
    omitted['unverifiedRequirements'].pop()
    omitted['fitCondition']['clause'] = 'you confirm B2 for calls'
    discovered = deepcopy(audit)
    discovered['unverifiedRequirements'][1]['reportIndex'] = None
    result, _, adapter = run(value, [omitted, discovered, generated, audit])
    assert len(result.unverified_requirements) == 2 and len(adapter.calls) == 4
    assert 'C1' in result.fit_condition


def test_audit_correction_can_complete_english_links_without_regeneration():
    value, generated, audit = unknown_english_pair()
    partial = deepcopy(audit)
    partial['unverifiedRequirements'].pop()
    result, _, adapter = run(value, [generated, partial, audit])
    assert len(result.unverified_requirements) == 2 and len(adapter.calls) == 3


def test_non_cefr_english_unknown_requirement_needs_no_extraction_index():
    value = input_value(profile={'englishLevel': None}, vacancy={'description': 'English customer calls required'})
    item = dict(field='englishLevel', requirement='English customer calls', taskQuote=value.vacancy.description, important=True)
    generated = raw(strengths=[], risks=['Verify English for calls'], unverifiedRequirements=[item], fitCondition=dict(clause='you confirm English for customer calls', riskIndex=0))
    audit = proof(value, requirements=[], unverifiedRequirements=[{**item, 'reportIndex': 0}], fitConditionSupported=True)
    result, _, adapter = run(value, [generated, audit])
    assert result.score == generated['score'] and len(adapter.calls) == 2
    assert result.unverified_requirements[0].requirement == item['requirement']


def test_same_grade_citations_cannot_replace_reading_with_another_calls_item():
    value, generated, audit = unknown_english_pair(['English B2 for calls', 'English B2 for reading manuals'], ['B2', 'B2'])
    generated['risks'] = ['Verify English B2']
    generated['fitCondition']['clause'] = 'you confirm English B2 for calls and reading manuals'
    audit['unverifiedRequirements'][1].update(requirement='B2 for client calls', taskQuote='English B2 for calls')
    with pytest.raises(LlmError) as error:
        run(value, [generated, audit, audit])
    assert error.value.code == 'invalid_output'


@pytest.mark.parametrize('count', [11, 20])
def test_all_supported_english_requirements_fit_in_the_report(count):
    quotes = [f'English B2 for task {index:02d}' for index in range(count)]
    value, generated, audit = unknown_english_pair(quotes, ['B2'] * count)
    generated['risks'] = ['Verify English B2']
    generated['fitCondition']['clause'] = 'you confirm English B2 for all listed activities'
    result, _, adapter = run(value, [generated, audit])
    assert len(result.unverified_requirements) == count
    assert [item.task_quote for item in result.unverified_requirements] == quotes
    assert len(adapter.calls) == 2 and result.score == generated['score']


@pytest.mark.parametrize('variant', ['short', 'broad', 'repeat', 'narrow_extraction', 'unicode'])
def test_linked_citations_can_differ_in_length_but_keep_the_original_occurrence(variant):
    quotes = ['English B2 for calls', 'English B2 for reading manuals']
    value, generated, audit = unknown_english_pair(quotes, ['B2', 'B2'])
    generated['risks'] = ['Verify English B2']
    generated['fitCondition']['clause'] = 'you confirm English B2 for calls and reading manuals'
    if variant == 'short':
        for item in audit['unverifiedRequirements']: item['taskQuote'] = item['taskQuote'].removeprefix('English ')
    elif variant == 'broad': audit['unverifiedRequirements'][1]['taskQuote'] = value.vacancy.description
    elif variant == 'repeat': value = input_value(profile={'englishLevel': None}, vacancy={'description': value.vacancy.description + ' English B2 for calls.'})
    elif variant == 'narrow_extraction': audit['englishRequirements'][1]['taskQuote'] = 'B2 for reading'
    else: value = input_value(profile={'englishLevel': None}, vacancy={'description': '📞 ' + value.vacancy.description})
    result, _, adapter = run(value, [generated, audit])
    assert len(result.unverified_requirements) == 2 and len(adapter.calls) == 2
    assert 'reading' in result.unverified_requirements[1].requirement


@pytest.mark.parametrize('variant', ['ambiguous', 'other_source'])
def test_linked_occurrence_cannot_be_chosen_from_another_quote_or_source(variant):
    value, _, audit = unknown_english_pair(['English B2 for calls', 'English B2 for reading manuals'], ['B2', 'B2'])
    if variant == 'ambiguous': audit['englishRequirements'][1]['taskQuote'] = value.vacancy.description
    else:
        value = input_value(profile={'englishLevel': None}, vacancy={'description': value.vacancy.description, 'skills': ['English B2 for reading manuals']})
        audit['englishRequirements'][1]['taskSource'] = 'skills.0'
        audit['unverifiedRequirements'][1]['taskQuote'] = 'English B2 for calls'
    with pytest.raises(ValueError):
        validate_english_extraction(model(audit), value)


def test_requirement_limit_rejects_twenty_one_items():
    quotes = [f'English B2 for task {index:02d}' for index in range(21)]
    _, generated, audit = unknown_english_pair(quotes, ['B2'] * 21)
    with pytest.raises(ValidationError): RawFitAnalysis.model_validate(generated)
    with pytest.raises(ValidationError): model(audit)
