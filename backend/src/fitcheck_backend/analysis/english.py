"""CEFR evidence tied to English; explicit requirements precede preferences."""
import re

ENGLISH = re.compile(r'\bEnglish\b|английск[а-яё]*', re.I)
LEVEL = re.compile(r'\b[ABC][12]\b\+?', re.I)
CLAUSE = re.compile(r'[/|,;.!?\n]|\s+(?:and|but|or|и|но|или)\s+', re.I)
BRACKET = re.compile(r'\([^()[\]]*\)|\[[^()[\]]*\]')
ANNOTATION_WORDS = {'level', 'proficiency', 'minimum', 'required', 'уровень', 'уровне', 'минимум'}
OTHER_LANGUAGE = re.compile(r'\b(?:German|French|Spanish|Italian|Portuguese|Dutch|Polish|Czech|Ukrainian|Russian|Arabic|Hindi|Chinese|Mandarin|Japanese|Korean|Turkish|Hebrew|Swedish|Danish|Norwegian|Finnish|Greek|Romanian|Hungarian|Thai|Vietnamese|Indonesian|Malay|Bengali|Urdu|Persian|Farsi|Swahili)\b|(?:немецк|французск|испанск|итальянск|португальск|нидерландск|голландск|польск|чешск|украинск|русск|арабск|китайск|японск|корейск|турецк|шведск|датск|норвежск|финск|греческ|румынск|венгерск|тайск|вьетнамск|индонезийск|малайск|бенгальск|персидск)[а-яё]*|хинди|иврит|урду|фарси|суахили', re.I)
SOFT = re.compile(r'\b(?:not\s+required|preferred|preferable|desired|optional|ideal(?:ly)?|nice[ -]to[ -]have)\b|желател[а-яё]*|предпочт[а-яё]*|не\s*обязател[а-яё]*|будет\s+плюсом', re.I)
HARD = re.compile(r'\b(?:required|mandatory|must|essential)\b|обязател|необходим|требуется|нужен', re.I)
RANKS = {'A1': 1, 'A2': 2, 'B1': 3, 'B2': 4, 'C1': 5, 'C2': 6}


def qualifier(text):
    preferences = list(SOFT.finditer(text))
    requirements = [match for match in HARD.finditer(text) if not any(
        match.start() >= preference.start() and match.end() <= preference.end() for preference in preferences)]
    found = sorted([(match.start(), 'soft') for match in preferences] +
        [(match.start(), 'hard') for match in requirements])
    return found[0][1] if found else None


def is_annotation(content: str) -> bool:
    # Tokenize the prefix once. Repeating groups containing optional whitespace
    # can backtrack exponentially when a CEFR annotation does not match.
    level = LEVEL.search(content)
    if level is None:
        return False
    words = [word for word in re.split(r'[\s:=–—-]+', content[:level.start()].strip().casefold()) if word]
    index = 0
    while index < len(words):
        if words[index] in ANNOTATION_WORDS:
            index += 1
        elif tuple(words[index:index + 2]) in {('at', 'least'), ('не', 'ниже')}:
            index += 2
        else:
            return False
    return True


def scopes(text: str) -> tuple[list[str], bool]:
    """Preserve ownership of CEFR annotations; isolate independent subjects.

    Positive annotation syntax inherits the parent language. Explicit English
    and foreign-language subjects form their own scopes. An unknown CEFR scope
    is ambiguous: it must not disappear behind a weaker English requirement.
    """
    nested, ambiguous = [], False
    while match := BRACKET.search(text):
        content = match.group()[1:-1]
        levels = list(LEVEL.finditer(content))
        foreign = OTHER_LANGUAGE.search(content)
        annotation = is_annotation(content) and not foreign and not ENGLISH.search(content)
        qualifier_only = SOFT.fullmatch(content.strip()) or HARD.fullmatch(content.strip())
        if qualifier_only or (annotation and len(levels) == 1):
            # This is one owned annotation, including its suffix qualifiers.
            replacement = ' '.join(CLAUSE.split(content))
        else:
            child, uncertain = scopes(content)
            nested.extend(child)
            foreign_owner = foreign and len(levels) == 1 and (foreign.start() < levels[0].start() or
                not content[levels[0].end():foreign.start()].strip())
            independent = ENGLISH.search(content) or foreign_owner
            ambiguous |= uncertain or bool(levels and not independent)
            replacement = ' '
        text = text[:match.start()] + replacement + text[match.end():]
    return [*CLAUSE.split(text), *nested], ambiguous


def required_english_rank(texts: list[str]) -> int | None:
    required, preferred = [], []
    ambiguous = False
    for text in texts:
        clauses, uncertain = scopes(text)
        ambiguous |= uncertain
        for clause in clauses:
            languages, levels = list(ENGLISH.finditer(clause)), list(LEVEL.finditer(clause))
            if not languages or not levels:
                # An unowned CEFR must not silently disappear behind a weaker
                # English requirement (for example an elliptical 'but C1').
                ambiguous |= bool(levels and not OTHER_LANGUAGE.search(clause))
                continue
            # A structural unit must have one English subject and one CEFR.
            # Never choose by character distance or borrow another language's
            # level. Conflicting/unsplit units cannot establish a strength.
            if len(languages) != 1 or len(levels) != 1 or OTHER_LANGUAGE.search(clause):
                ambiguous = True
                continue
            kind = qualifier(clause)
            (preferred if kind == 'soft' else required).append(RANKS[levels[0].group()[:2].upper()])
    if ambiguous:
        return None
    if required or preferred:
        return max(required or preferred)
    return None if any(ENGLISH.search(text) for text in texts) and any(LEVEL.search(text) for text in texts) else 0
