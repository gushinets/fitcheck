"""One source of structured-audit regressions, shared with the TS gate."""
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

CASES = json.loads((Path(__file__).resolve().parents[3] / 'test-fixtures/english-audit-regressions.json').read_text())


@pytest.mark.parametrize('case', CASES, ids=lambda case: case['id'])
def test_shared_english_audit_regression(case):
    value = input_value(profile={'englishLevel': case['profile']}, vacancy=case['job'])
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'strengths': ['english']})
    proof = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], **case['audit']))
    if case['accepted']:
        validate_english_strength(raw, proof, value)
    else:
        with pytest.raises(ValueError):
            validate_english_strength(raw, proof, value)


@pytest.mark.parametrize('case', [case for case in CASES if case['accepted']], ids=lambda case: case['id'])
def test_shared_valid_cases_publish_without_retry_or_score_change(case):
    value = input_value(profile={'englishLevel': case['profile']}, vacancy=case['job'])
    raw = {**DATA['analysis'], 'strengths': ['english']}
    audit = dict(supported=True, unsupportedClaims=[], **case['audit'])
    gateway, context, _, adapter = components([ProviderReply(json.dumps(item), 12, 4, None, None) for item in [raw, audit]])
    result = asyncio.run(AnalysisExecutor(gateway).run(context, value))
    assert len(adapter.calls) == 2
    assert result.score == raw['score'] and result.breakdown.english == raw['breakdown']['english']
    assert result.strength_evidence[0].id == 'english'


@pytest.mark.parametrize('case', [case for case in CASES if not case['accepted']], ids=lambda case: case['id'])
def test_shared_invalid_cases_cannot_bypass_validation_by_omitting_strength(case):
    value = input_value(profile={'englishLevel': case['profile']}, vacancy=case['job'])
    raw = RawFitAnalysis.model_validate({**DATA['analysis'], 'score': 100, 'strengths': [],
        'breakdown': {**DATA['analysis']['breakdown'], 'english': 100}})
    proof = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[], **case['audit']))
    with pytest.raises(ValueError):
        validate_english_strength(raw, proof, value)
