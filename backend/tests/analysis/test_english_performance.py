"""Bound the parser's CPU work without letting a ReDoS hang pytest itself."""
import subprocess
import sys
from pathlib import Path


def test_annotation_prefixes_finish_within_a_bounded_process():
    source_root = str(Path(__file__).resolve().parents[2] / 'src')
    script = f'''
import sys
sys.path.insert(0, {source_root!r})
from fitcheck_backend.analysis.english import required_english_rank

cases = [
    ('minimum B2', 4),
    ('at least B2', 4),
    ('не ниже B2', 4),
    ('level ' * 1000 + '!', 0),
    ('level ' * 1000 + '! B2', None),
    ('at least ' * 1000 + '! B2', None),
    ('level ' * 1000 + 'B2', 4),
]
for annotation, expected in cases:
    assert required_english_rank(['English (' + annotation + ')']) == expected
'''
    subprocess.run([sys.executable, '-c', script], check=True, capture_output=True, timeout=5)


def test_source_evidence_index_finishes_with_maximum_sized_fields():
    root = Path(__file__).resolve().parents[2]
    script = f'''
import sys
sys.path[:0] = [{str(root / 'src')!r}, {str(root / 'tests')!r}]
from analysis_fixtures import DATA, input_value
from fitcheck_backend.analysis.english_audit import validate_english_strength
from fitcheck_backend.analysis.schemas import RawFitAnalysis, EnglishGroundingAudit

raw = RawFitAnalysis.model_validate({{**DATA['analysis'], 'strengths': ['english']}})
cases = [
    ('German A2 required. English B2 required. ' * 450, 'English B2 required.', 'B2', True, True),
    ('A2 ' * 6500, ('A2 ' * 160).strip(), 'A2', True, True),
    ('German (' + 'CEFR ' * 2000 + 'A2) required.', 'A2', 'A2', True, True),
    ('English C1 preferred. ' * 900, 'English C1 preferred.', 'C1', True, False),
    ('Nice to have:\\nEnglish C1\\n' * 700, 'English C1', 'C1', True, False),
    ('C1' + ' is' * 5000 + ' preferred', 'C1', 'C1', True, False),
    ('English support. ' + 'A2 ' * 6400, ('A2 ' * 160).strip(), 'A2', True, False),
]
for source, quote, level, allowed, required in cases:
    value = input_value(vacancy={{'title': 'English abcdefghijklmnopqrstuvwxyz', 'description': source}})
    item = dict(level=level, required=required, taskQuote=quote, taskSource='description',
        languageContext=dict(source='title', quote='English support'))
    audit = EnglishGroundingAudit.model_validate(dict(supported=True, unsupportedClaims=[],
        englishRequirementsComplete=True, englishRequirements=[{{**item, 'languageContext': dict(source='title', quote=value.vacancy.title[:length])}} for length in range(9, 29)]))
    try:
        validate_english_strength(raw, audit, value)
    except ValueError:
        assert not allowed
    else:
        assert allowed
'''
    subprocess.run([sys.executable, '-c', script], check=True, capture_output=True, timeout=5)
