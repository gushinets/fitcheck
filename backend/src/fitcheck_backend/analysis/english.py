"""CEFR evidence tied to English; explicit requirements precede preferences."""
import re

AFTER = re.compile(r'(?:\bEnglish\b|английск[а-яё]*)[\s:(=–—-]*(?:(?:level|proficiency|at\s+least|minimum|required|of|is|на|уровне|уровень|уровня|не\s+ниже)[\s:(=–—-]*){0,6}([ABC][12])\b\+?', re.I)
BEFORE = re.compile(r'\b([ABC][12])\b\+?[\s:()=–—-]*(?:(?:level|proficiency|of|in|уровень|по)[\s:(=–—-]*){0,4}(?:English\b|английск[а-яё]*)', re.I)
SOFT = re.compile(r'\b(?:not\s+required|preferred|preferable|desired|optional|ideal(?:ly)?|nice[ -]to[ -]have)\b|желател|предпочт|не\s*обязател|будет\s+плюсом', re.I)
HARD = re.compile(r'\b(?:required|mandatory|must|essential)\b|обязател|необходим|требуется|нужен', re.I)
RANKS = {'A1': 1, 'A2': 2, 'B1': 3, 'B2': 4, 'C1': 5, 'C2': 6}


def qualifier(text, *, last=False):
    preferences = list(SOFT.finditer(text))
    requirements = [match for match in HARD.finditer(text) if not any(
        match.start() >= preference.start() and match.end() <= preference.end() for preference in preferences)]
    found = sorted([(match.start(), 'soft') for match in preferences] +
        [(match.start(), 'hard') for match in requirements])
    return found[-1 if last else 0][1] if found else None


def required_english_rank(texts: list[str]) -> int:
    required, preferred = [], []
    for text in texts:
        for clause in re.split(r'[,;.!?\n]', text):
            matches = sorted([*AFTER.finditer(clause), *BEFORE.finditer(clause)], key=lambda match: match.start())
            for index, match in enumerate(matches):
                following = clause[match.end():matches[index + 1].start() if index + 1 < len(matches) else len(clause)]
                preceding = clause[matches[index - 1].end() if index else 0:match.start()]
                kind = qualifier(following) or qualifier(preceding, last=True)
                (preferred if kind == 'soft' else required).append(RANKS[match.group(1).upper()])
    return max(required or preferred, default=0)
