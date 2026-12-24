"""Legacy/offline filter; audited production admission uses english_audit.py."""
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


def qualifier(text, *, last=False):
    preferences = list(SOFT.finditer(text))
    requirements = [match for match in HARD.finditer(text) if not any(
        match.start() >= preference.start() and match.end() <= preference.end() for preference in preferences)]
    found = sorted([(match.start(), 'soft') for match in preferences] +
        [(match.start(), 'hard') for match in requirements])
    return found[-1 if last else 0][1] if found else None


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


def statements(text: str):
    # Sentence boundaries outside brackets separate independent task context.
    start, stack = 0, []
    for index, char in enumerate(text):
        if char in '([':
            stack.append(char)
        elif stack and ((char == ')' and stack[-1] == '(') or (char == ']' and stack[-1] == '[')):
            stack.pop()
        if not stack and char in '.;!?\n':
            yield text[start:index]
            start = index + 1
    yield text[start:]


def foreign_owns_level(text: str, level) -> bool:
    # A language name is not a requirement by itself ("German customers").
    # Ownership requires a level phrase between that language and its CEFR.
    before, after = None, None
    for language in OTHER_LANGUAGE.finditer(text):
        if language.end() <= level.start():
            before = language
        elif language.start() >= level.end():
            after = language
            break
    for language in (before, after):
        if language is not None:
            bridge = text[language.end():level.start()] if language.end() <= level.start() else text[level.end():language.start()]
            suffix = text[language.end():].strip()
            named_language = bridge.strip().casefold() in {'for', 'для', 'по', 'in'} and (not suffix or SOFT.fullmatch(suffix) or HARD.fullmatch(suffix))
            if is_annotation(bridge + level.group()) or named_language:
                return True
    return False


def english_qualifier(text: str, language, level):
    start, end = min(language.start(), level.start()), max(language.end(), level.end())
    # Independent predicates separated by dashes cannot lend their optionality
    # to the English phrase. Prefer its own suffix over preceding context.
    before = re.split(r'[–—]| - ', text[:start])[-1]
    after = re.split(r'[–—]| - ', text[end:])[0]
    return qualifier(after) or qualifier(text[start:end]) or qualifier(before, last=True)


def orphan_language_requirement(text: str, level) -> bool:
    # Only an unowned level/qualifier phrase is a linguistic uncertainty.
    # "Design an A2 poster" and "A2 poster required" are task context.
    prefix = text[:level.start()].strip()
    prefix_qualifier = SOFT.match(prefix) or HARD.match(prefix)
    annotation = is_annotation(text) or (prefix_qualifier and
        is_annotation(prefix[prefix_qualifier.end():] + level.group()))
    if not annotation:
        return False
    suffix = text[level.end():].strip()
    purpose = suffix.split()[0].casefold() in {'for', 'для', 'speaking', 'reading', 'writing', 'listening', 'oral', 'written', 'устно', 'письменно'} if suffix else False
    return bool(prefix.strip(':=–—-')) or not suffix or purpose or bool(SOFT.match(suffix) or HARD.match(suffix))


def coordinated_clauses(text: str):
    start, coordinated = 0, False
    for boundary in CLAUSE.finditer(text):
        yield text[start:boundary.start()], coordinated
        coordinated = boundary.group().strip().casefold() in {'and', 'but', 'и', 'но'}
        start = boundary.end()
    yield text[start:], coordinated


def scopes(text: str) -> tuple[list[tuple[str, bool]], bool]:
    """Preserve ownership of CEFR annotations; isolate independent subjects.

    Positive annotation syntax inherits the parent language. Explicit English
    and foreign-language subjects form their own scopes. An unknown CEFR scope
    is ambiguous: it must not disappear behind a weaker English requirement.
    """
    nested, ambiguous = [], False
    while match := BRACKET.search(text):
        content = match.group()[1:-1]
        levels = list(LEVEL.finditer(content))
        foreign_owner = len(levels) == 1 and foreign_owns_level(content, levels[0])
        annotation = is_annotation(content) and not foreign_owner and not ENGLISH.search(content)
        qualifier_only = SOFT.fullmatch(content.strip()) or HARD.fullmatch(content.strip())
        if qualifier_only or (annotation and len(levels) == 1):
            # This is one owned annotation, including its suffix qualifiers.
            replacement = ' ' + ' '.join(CLAUSE.split(content)) + ' '
        else:
            child, uncertain = scopes(content)
            nested.extend(child)
            independent = ENGLISH.search(content) or foreign_owner
            ambiguous |= uncertain or bool(levels and not independent)
            replacement = ' '
        text = text[:match.start()] + replacement + text[match.end():]
    return [*coordinated_clauses(text), *nested], ambiguous


def required_english_rank(texts: list[str]) -> int | None:
    required, preferred, uncertain_levels = [], [], []
    ambiguous = False
    for statement in (part for text in texts for part in statements(text)):
        clauses, uncertain = scopes(statement)
        ambiguous |= uncertain and bool(ENGLISH.search(statement))
        english_context = False
        for clause, coordinated in clauses:
            if not coordinated:
                english_context = False
            languages, levels = list(ENGLISH.finditer(clause)), list(LEVEL.finditer(clause))
            if not languages or not levels:
                if english_context and len(levels) == 1 and orphan_language_requirement(clause, levels[0]) and not foreign_owns_level(clause, levels[0]):
                    # A coordinated level phrase inherits the established
                    # English subject, including its own required/preferred role.
                    inherited = 'English ' + clause
                    kind = english_qualifier(inherited, ENGLISH.search(inherited), LEVEL.search(inherited))
                    (preferred if kind == 'soft' else required).append(RANKS[levels[0].group()[:2].upper()])
                    continue
                english_context = False
                # An unowned CEFR must not silently disappear behind a weaker
                # English requirement (for example an elliptical 'but C1').
                uncertain_levels.extend(RANKS[level.group()[:2].upper()] for level in levels
                    if orphan_language_requirement(clause, level) and not foreign_owns_level(clause, level))
                continue
            # A structural unit must have one English subject and one CEFR.
            # Never choose by character distance or borrow another language's
            # level. Conflicting/unsplit units cannot establish a strength.
            if len(languages) != 1 or len(levels) != 1 or foreign_owns_level(clause, levels[0]):
                ambiguous = True
                english_context = False
                continue
            english_context = True
            kind = english_qualifier(clause, languages[0], levels[0])
            (preferred if kind == 'soft' else required).append(RANKS[levels[0].group()[:2].upper()])
    # An unowned lower grade cannot invalidate a proven English minimum. A
    # higher linguistic hint can hide an unmet requirement and stays uncertain.
    minimum = max(required or preferred, default=0)
    if ambiguous or any(rank > minimum for rank in uncertain_levels):
        return None
    if required or preferred:
        return max(required or preferred)
    return None if any(ENGLISH.search(text) for text in texts) and any(LEVEL.search(text) for text in texts) else 0
