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
        outputs += [{**generated, 'strengths': []}, dict(supported=True, unsupportedClaims=[])]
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
