"""The independent auditor classifies language and priority; code checks facts."""
import re

from .types import AnalysisInput

RANKS = {'A1': 1, 'A2': 2, 'B1': 3, 'B2': 4, 'C1': 5, 'C2': 6}
PROFILE_RANKS = {'Basic': 2, 'Intermediate': 3, 'Upper Intermediate': 4, 'Advanced': 5, 'Fluent': 6}
# Complete CEFR tokens only. Neither punctuation nor surrounding words assign
# a language, a requirement role, or a modality to these lexical occurrences.
CEFR_TOKEN = re.compile(r'(?<!\w)([ABC][12])(?!\w)', re.I)


def english_source_evidence(value):
    sources = {'title': value.vacancy.title, 'description': value.vacancy.description,
        **{f'skills.{index}': skill for index, skill in enumerate(value.vacancy.skills)}}
    return sources, {field: [(match.start(), match.end(), match[1].upper()) for match in CEFR_TOKEN.finditer(source)]
        for field, source in sources.items()}


def english_strength_task_fields(audit, value):
    rank = PROFILE_RANKS.get(value.profile.english_level)
    if rank is None:
        return []
    return list(dict.fromkeys(source for item in audit.english_requirements if RANKS[item.level] <= rank
        for source in (item.task_source, item.language_context.source)))


def _cited_token_positions(source, quote, level, tokens):
    starts = []
    offset = source.find(quote)
    while offset >= 0:
        starts.append(offset)
        offset = source.find(quote, offset + 1)
    if not starts:
        return
    cursor = 0
    for start, end, grade in tokens:
        while cursor + 1 < len(starts) and starts[cursor + 1] <= start:
            cursor += 1
        if grade == level and starts[cursor] <= start and end <= starts[cursor] + len(quote):
            yield (start, end)


def _cites_complete_token(source, quote, level, tokens):
    return next(_cited_token_positions(source, quote, level, tokens), None) is not None


def validate_english_extraction(audit, value, *, evidence=None):
    if not audit.english_requirements_complete:
        raise ValueError('Independently complete the English requirement audit against every original task field.')
    sources, tokens = evidence if evidence is not None else english_source_evidence(value)
    if value.profile.english_level is None:
        checked = getattr(audit, 'unverified_requirements', None)
        if checked is None:
            raise ValueError('Return the audited unverifiedRequirements list for unknown English.')
        linked = set()
        for item in checked:
            index = item.english_requirement_index
            if index is None:
                continue
            if item.field != 'englishLevel' or index >= len(audit.english_requirements) or index in linked:
                raise ValueError('Correct the distinct englishRequirementIndex links in unverifiedRequirements.')
            requirement = audit.english_requirements[index]
            source = sources.get(requirement.task_source)
            if source is None:
                raise ValueError('The linked English requirement must name an existing task source.')
            anchors = set(_cited_token_positions(source, requirement.task_quote, requirement.level, tokens[requirement.task_source]))
            cited = set(_cited_token_positions(source, item.task_quote, requirement.level, tokens[requirement.task_source]))
            if not anchors or not anchors.issubset(cited):
                raise ValueError('The unverified quote must cover the same original CEFR occurrence(s) in the linked taskSource; narrow an ambiguous extraction quote.')
            linked.add(index)
        if linked != set(range(len(audit.english_requirements))):
            raise ValueError('Every extracted English requirement needs its own linked unverifiedRequirements item.')
    identities = set()
    for item in audit.english_requirements:
        if not any(match[1].upper() == item.level for match in CEFR_TOKEN.finditer(item.task_quote)):
            raise ValueError('The requirement quote must contain its complete CEFR token.')
        field = item.task_source
        if field not in sources or not _cites_complete_token(sources[field], item.task_quote, item.level, tokens[field]):
            raise ValueError('Cite the exact original task source and a complete CEFR occurrence; fragments of B2B are not CEFR tokens.')
        context = item.language_context
        if context.source not in sources or context.quote not in sources[context.source]:
            raise ValueError('Linked evidence requires taskSource and an exact context quote in its named original field.')
        # Whether evidence needs a semantic link, and what it establishes, is
        # decided independently by the auditor. Provided links cannot be fake.
        identity = (item.level, item.required, item.task_source, item.task_quote,
            (context.source, context.quote))
        if identity in identities:
            raise ValueError('Duplicate English requirement evidence must be corrected by the auditor.')
        identities.add(identity)


INSTRUCTIONS = (
    ' Always independently return englishRequirementsComplete and englishRequirements from all original '
    'title/description/skills, even for unknown profiles; [] establishes no minimum. You classify language '
    'ownership, required/preferred, negation, headings/lists, modalities, cross-field links and completeness, '
    'distinguishing candidate proficiency from client/content language, other languages, paper sizes and B2B. Read '
    'beyond quotes; interpret skills in full context. Every entry needs level A1..C2, required, literal taskQuote '
    'containing that level, taskSource (title/description/skills.N, zero-based) and languageContext {source,quote} '
    'linking the same English requirement; inline links may repeat. Basic=A2, Intermediate=B1, Upper '
    'Intermediate=B2, Advanced=C1, Fluent=C2. Compare highest required, else highest preference. Independently '
    'check English even without an english strength. Explain known comparisons and controlling CEFR in '
    'summary/risks; a verified strength suffices for a match. Reject missing comparisons, unsupported strengths, '
    'full English fit for mandatory mismatch or zero fit for met minimum. Literal citations alone do not prove '
    'semantic correctness.'
)

def validate_english_strength(raw, audit, value: AnalysisInput, *, evidence=None):
    # Validate the comparison independently of the generator's strength choice.
    selected = 'english' in raw.strengths
    if not getattr(audit, 'english_requirements_complete', False):
        raise ValueError('A complete independent English requirement extraction is required even when English is absent from strengths.')
    evidence = evidence if evidence is not None else english_source_evidence(value)
    validate_english_extraction(audit, value, evidence=evidence)
    requirements = audit.english_requirements
    if not requirements:
        if selected:
            raise ValueError('Remove the English strength: an empty extraction does not establish a CEFR match. Do not invent a level or change the score merely because extraction is empty.')
        return
    if value.profile.english_level is None:
        if selected:
            raise ValueError('Unknown English cannot be a confirmed strength.')
        return
    required = [RANKS[item.level] for item in requirements if item.required]
    preferred = [RANKS[item.level] for item in requirements if not item.required]
    rank = PROFILE_RANKS[value.profile.english_level]
    minimum = max(required or preferred)
    meets = rank >= minimum
    if selected and not meets:
        raise ValueError('Remove the English strength: the actual profile level does not meet the independently extracted English minimum.')
    if required and not meets and (raw.breakdown.english == 100 or raw.score == 100):
        raise ValueError('A mandatory English mismatch cannot receive full English fit or a perfect overall fit. Reflect the actual gap using the existing scoring model.')
    if meets and raw.breakdown.english == 0:
        raise ValueError('The profile meets the English minimum; zero English fit contradicts that comparison. Use the existing scoring model.')
