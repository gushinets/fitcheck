"""A: contract decisions; B: publication with explicitly prepared gold audits.

The original job/profile/audit/accepted fields remain unchanged in the corpus.
NLP rejection expectations now belong to evaluation annotations, not this gate.
"""
import asyncio
import json
from pathlib import Path

import pytest
from analysis_fixtures import DATA, input_value
from llm_fakes import components
from fitcheck_backend.analysis.english_audit import validate_english_strength
from fitcheck_backend.analysis.executor import AnalysisExecutor
from fitcheck_backend.analysis.schemas import EnglishGroundingAudit, RawFitAnalysis
from fitcheck_backend.llm.types import ProviderReply

ROOT = Path(__file__).resolve().parents[3]
CASES = json.loads((ROOT / 'test-fixtures/english-audit-regressions.json').read_text(encoding='utf-8'))
LEGACY = json.loads((ROOT / 'test-fixtures/english-audit-evaluation-legacy.json').read_text(encoding='utf-8'))


def restore(base, patch):
    value = {**base, **patch['set']}
    for key in patch['omit']:
        value.pop(key, None)
    return value


GOLD_CASES = CASES + [{**case, 'job': restore(LEGACY['bases']['job'], case['jobPatch']),
    'profileData': restore(LEGACY['bases']['profile'], case['profilePatch'])} for case in LEGACY['cases']]


def request(case):
    return input_value(profile=case.get('profileData', {'englishLevel': case['profile']}), vacancy=case['job'])


@pytest.mark.parametrize('case', CASES, ids=lambda case: case['id'])
def test_contract_uses_structured_roles_without_reclassifying_text(case):
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    proof = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], **case['contractAudit']))
    if case['contractExpected']['strengthAllowed']:
        validate_english_strength(raw, proof, request(case))
    else:
        with pytest.raises(ValueError):
            validate_english_strength(raw, proof, request(case))


@pytest.mark.parametrize('case', CASES, ids=lambda case: case['id'])
def test_contract_validates_numeric_comparison_without_an_english_strength(case):
    proof = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], **case['contractAudit']))
    required = [item.level for item in proof.english_requirements if item.required]
    levels = required or [item.level for item in proof.english_requirements]
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'score': 100, 'strengths': [],
        'summary': 'English comparison: ' + ' '.join(levels), 'breakdown': {**DATA['analysis']['breakdown'], 'english': 100}})
    if case['contractExpected']['perfectReportWithoutStrengthAllowed']:
        validate_english_strength(raw, proof, request(case))
    else:
        with pytest.raises(ValueError):
            validate_english_strength(raw, proof, request(case))


@pytest.mark.parametrize('case', GOLD_CASES, ids=lambda case: case['id'])
def test_prepared_gold_audit_publishes_or_rejects_uncertainty_with_original_limits(case):
    from fitcheck_backend.llm.errors import LlmError
    value = request(case)
    reference = case['evaluation']
    audit = dict(supported=True, unsupportedClaims=[], englishRequirementsComplete=reference['complete'],
        englishRequirements=reference['englishRequirements'])
    ranks = {'A1': 1, 'A2': 2, 'B1': 3, 'B2': 4, 'C1': 5, 'C2': 6}
    profiles = {'Basic': 2, 'Intermediate': 3, 'Upper Intermediate': 4, 'Advanced': 5, 'Fluent': 6}
    required = [ranks[item['level']] for item in reference['englishRequirements'] if item['required']]
    preferred = [ranks[item['level']] for item in reference['englishRequirements'] if not item['required']]
    minimum = max(required or preferred) if required or preferred else None
    matches = bool(minimum and value.profile.english_level and profiles[value.profile.english_level] >= minimum)
    level = next((name for name, rank in ranks.items() if rank == minimum), '')
    raw = {**DATA['analysis'], 'strengths': ['english'] if matches else [],
        'summary': f'English {"meets" if matches else "is below"} {level}.' if level else 'No English CEFR requirement.',
        'breakdown': {**DATA['analysis']['breakdown'], 'english': DATA['analysis']['breakdown']['english'] if matches or not minimum else 35}}
    if value.profile.experience_years is None or value.profile.english_level is None or not value.profile.work_formats:
        audit['unverifiedRequirements'] = []
    outputs = [raw, audit] if reference['complete'] else [raw, audit, audit]
    gateway, context, ledger, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in outputs])
    if not reference['complete']:
        with pytest.raises(LlmError) as error:
            asyncio.run(AnalysisExecutor(gateway).run(context, value))
        assert error.value.code == 'invalid_output'
        assert len(adapter.calls) == 3
        return
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert len(adapter.calls) == 2
    assert result.score == raw['score'] and result.breakdown.english == raw['breakdown']['english']
    assert bool(result.strengths) is matches
    assert all(row['state'] == 'succeeded' for row in ledger.rows.values())


def test_original_201_regression_inputs_and_historical_expectations_are_preserved():
    import hashlib
    original = [{key: case[key] for key in ['id', 'profile', 'job', 'audit', 'accepted']} for case in CASES[:201]]
    digest = hashlib.sha256(json.dumps(original, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    assert digest == '01960f2c6fac84098483502ba0c339cb02cc15ba90ec77179285fd7395ef1d7c'
    assert len(LEGACY['cases']) == 245
    assert len({case['origin'] for case in LEGACY['cases']}) == 35
