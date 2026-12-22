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
