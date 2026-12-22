import pytest
from analysis_fixtures import input_value
from fitcheck_backend.analysis.english import required_english_rank
from fitcheck_backend.analysis.grounding import build_strength_evidence


@pytest.mark.parametrize('text,rank', [
    ('English level: B2', 4),
    ('Английский на уровне B2', 4),
    ('B2+ English', 4),
    ('English: at least B2', 4),
    ('English proficiency (B2)', 4),
    ('Английский: не ниже B2', 4),
    ('English B2 required, English C1 preferred', 4),
    ('English B2 required and English C1 preferred', 4),
    ('English C1 preferred; English B2 required', 4),
    ('Preferred: C1 English; required: B2 English', 4),
    ('English C1 required; English B2 preferred', 5),
    ('English C1 preferred', 5),
    ('Необязательный английский C1; английский B2 обязателен', 4),
    ('Not required: C1 English; required: B2 English', 4),
    ('English B2 required, German C1 required', 4),
    ('English A2 required', 2),
])
def test_required_english_rank(text, rank):
    assert required_english_rank([text]) == rank


@pytest.mark.parametrize('level,eligible', [(None, False), ('Basic', False), ('Upper Intermediate', True), ('Advanced', True)])
@pytest.mark.parametrize('source', ['title', 'description', 'skills'])
def test_b2_evidence_from_each_task_source(level, eligible, source):
    job = {'title': 'Build a dashboard', 'description': 'Build a React app', 'skills': []}
    job[source] = ['English level: B2'] if source == 'skills' else 'English level: B2'
    facts = build_strength_evidence(input_value(profile={'englishLevel': level}, vacancy=job))
    english = [fact for fact in facts if fact.id == 'english']
    assert bool(english) is eligible
    if english:
        assert english[0].task_fields == ['skills.0' if source == 'skills' else source]
