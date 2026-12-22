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
    ('English C1 (preferred); English B2 required', 4),
    ('Английский C1 (желателен); английский B2 обязателен', 4),
    ('English preferred at C1; English B2 required', 4),
    ('English B2 required and German C1 preferred', 4),
    ('German C1 required and English B2 required', 4),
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


@pytest.mark.parametrize('text', [
    'English at B2 level',
    'English must be at least B2',
    'Английский язык не ниже B2',
])
def test_free_form_connectors_do_not_hide_b2(text):
    assert required_english_rank([text]) == 4
    facts = build_strength_evidence(input_value(profile={'englishLevel': 'Basic'}, vacancy={'description': text}))
    assert 'english' not in [fact.id for fact in facts]


@pytest.mark.parametrize('text', [
    'Обязателен английский C1 (немецкий B2 желателен). Для чтения требуется английский B2.',
    'English C1 required (German B2 preferred). English B2 required for reading.',
    'English C1 required [German B2 preferred]; English B2 required for reading.',
])
def test_nested_other_language_preference_cannot_downgrade_required_english(text):
    assert required_english_rank([text]) == 5
    facts = build_strength_evidence(input_value(profile={'englishLevel': 'Upper Intermediate'}, vacancy={'description': text}))
    assert 'english' not in [fact.id for fact in facts]


def test_ambiguous_cefr_does_not_grant_an_english_strength():
    text = 'English is required. The role also mentions level B2.'
    assert required_english_rank([text]) is None
    assert required_english_rank(['English required', 'Level B2']) is None
    facts = build_strength_evidence(input_value(profile={'englishLevel': 'Basic'}, vacancy={'description': text}))
    assert 'english' not in [fact.id for fact in facts]
