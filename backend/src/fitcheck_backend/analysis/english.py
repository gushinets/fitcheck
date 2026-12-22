"""CEFR evidence tied to English; explicit requirements precede preferences."""
import re

ENGLISH = re.compile(r'\bEnglish\b|английск[а-яё]*', re.I)
LEVEL = re.compile(r'\b[ABC][12]\b\+?', re.I)
CLAUSE = re.compile(r'[,;.!?\n]|\s+(?:and|but|or|и|но|или)\s+', re.I)
BRACKET = re.compile(r'\([^()]*\)|\[[^\[\]]*\]')
ANNOTATION = re.compile(r'\s*(?:(?:level|proficiency|уровень)\s*[:=]?\s*)?[ABC][12]\+?\s*', re.I)
SOFT = re.compile(r'\b(?:not\s+required|preferred|preferable|desired|optional|ideal(?:ly)?|nice[ -]to[ -]have)\b|желател[а-яё]*|предпочт[а-яё]*|не\s*обязател[а-яё]*|будет\s+плюсом', re.I)
HARD = re.compile(r'\b(?:required|mandatory|must|essential)\b|обязател|необходим|требуется|нужен', re.I)
RANKS = {'A1': 1, 'A2': 2, 'B1': 3, 'B2': 4, 'C1': 5, 'C2': 6}


def qualifier(text, *, last=False):
    preferences = list(SOFT.finditer(text))
    requirements = [match for match in HARD.finditer(text) if not any(
        match.start() >= preference.start() and match.end() <= preference.end() for preference in preferences)]
    found = sorted([(match.start(), 'soft') for match in preferences] +
        [(match.start(), 'hard') for match in requirements])
    return found[-1 if last else 0][1] if found else None


def scopes(text: str):
    # Isolate nested language requirements. A bare CEFR annotation belongs to
    # its parent ("English proficiency (B2)"), not to a separate language.
    nested = []
    while match := BRACKET.search(text):
        content = match.group()[1:-1]
        if ANNOTATION.fullmatch(content) or SOFT.fullmatch(content.strip()) or HARD.fullmatch(content.strip()):
            replacement = content
        else:
            nested.extend(scopes(content))
            replacement = ' '
        text = text[:match.start()] + replacement + text[match.end():]
    return [*CLAUSE.split(text), *nested]


def required_english_rank(texts: list[str]) -> int | None:
    required, preferred = [], []
    for text in texts:
        for clause in scopes(text):
            levels = list(LEVEL.finditer(clause))
            for english in ENGLISH.finditer(clause):
                if not levels:
                    continue
                # Free-form connectors do not determine recognition. Associate
                # the nearest CEFR token, with qualifier boundaries at other
                # levels and language mentions rather than across the sentence.
                level = min(levels, key=lambda match: max(english.start() - match.end(), match.start() - english.end(), 0))
                index = levels.index(level)
                start, end = min(english.start(), level.start()), max(english.end(), level.end())
                following = clause[end:levels[index + 1].start() if index + 1 < len(levels) else len(clause)]
                preceding = clause[levels[index - 1].end() if index else 0:start]
                kind = qualifier(following) or qualifier(clause[start:end]) or qualifier(preceding, last=True)
                (preferred if kind == 'soft' else required).append(RANKS[level.group()[:2].upper()])
    if required or preferred:
        return max(required or preferred)
    # English and CEFR evidence with no local association is ambiguous, not an
    # absent requirement. Do not grant a strength based on a failed parse.
    return None if any(ENGLISH.search(text) for text in texts) and any(LEVEL.search(text) for text in texts) else 0
