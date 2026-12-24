"""Tokenize monetary units, then normalize complete amounts and ranges."""
from dataclasses import dataclass
from decimal import Decimal
import re
import unicodedata

from .currency_codes import ISO_CURRENCY_CODES
from .fields import NUMBER, amount, currency
from .payment_periods import PERIOD_ONLY, PERIOD_PREFIX

# Every alternative starts with a non-whitespace character, without an optional
# whitespace prefix that could backtrack at every offset of a whitespace run.
TOKEN = re.compile(rf'(?P<number>{NUMBER})|(?P<word>[^\W\d_]+\.?)|(?P<symbol>\S)')
RANGE = re.compile(r'\s*(?:[-–—]|to|до)\s*', re.I)
MULTIPLIERS = {'k': 1000, 'тыс': 1000, 'm': 1000000, 'млн': 1000000}
DOLLAR_QUALIFIERS = {
    'US': 'USD', 'USD': 'USD', 'C': 'CAD', 'CA': 'CAD', 'CAD': 'CAD',
    'A': 'AUD', 'AU': 'AUD', 'AUD': 'AUD', 'NZ': 'NZD', 'NZD': 'NZD',
    'HK': 'HKD', 'HKD': 'HKD', 'SG': 'SGD', 'SGD': 'SGD',
    'R': 'BRL',
}
TECHNOLOGY_HEADS = frozenset({
    'integration', 'integrations', 'backend', 'developer', 'developers', 'development',
    'experience', 'project', 'projects', 'application', 'applications', 'app', 'apps',
    'website', 'websites', 'code', 'coding', 'programming', 'api', 'apis', 'framework',
    'интеграция', 'разработчик', 'разработка', 'проект', 'приложение', 'сайт', 'бэкенд',
})


@dataclass(frozen=True)
class Token:
    start: int
    end: int
    text: str
    kind: str


@dataclass(frozen=True)
class Amount:
    start: int
    end: int
    number: Decimal
    multiplier: int | None
    currencies: tuple[str, ...]


@dataclass(frozen=True)
class Price:
    start: int
    end: int
    minimum: float
    maximum: float | None
    currencies: frozenset[str]


@dataclass(frozen=True)
class UnitLine:
    currency: str | None
    period: str | None


def _currency_at(tokens, index):
    if not 0 <= index < len(tokens):
        return None
    token = tokens[index]
    if token.kind == 'word':
        word = token.text.rstrip('.')
        code = word.upper()
        if index + 1 < len(tokens) and tokens[index + 1].text == '$':
            qualifier = DOLLAR_QUALIFIERS.get(code)
            if qualifier is None and (currency(word) or (word.isupper() and word in ISO_CURRENCY_CODES)):
                qualifier = currency(word) or word
            if qualifier is None and token.end == tokens[index + 1].start and word.isascii() and 1 <= len(word) <= 3:
                qualifier = code + '$'  # Preserve an unknown qualified dollar; never fall back to USD.
            # A/a separated from $ is an English article. A$ is AUD.
            if qualifier and (code != 'A' or token.end == tokens[index + 1].start):
                return index + 2, qualifier
        supported = currency(word)
        if supported:
            return index + 1, supported
        # Ordinary acronyms are not currencies. Requiring uppercase for other
        # ISO codes also avoids English words such as "all" (ALL) and "try".
        if word.isupper() and word in ISO_CURRENCY_CODES:
            return index + 1, word
    elif token.kind == 'symbol' and unicodedata.category(token.text) == 'Sc':
        return index + 1, currency(token.text) or token.text
    return None


def unit_line(text):
    """Parse a whole currency/period declaration, in either order."""
    text = text.strip().rstrip(':')
    tokens = [Token(m.start(), m.end(), m[0], m.lastgroup) for m in TOKEN.finditer(text)]
    unit = _currency_at(tokens, 0)
    if unit is not None:
        rest = text[tokens[unit[0] - 1].end:].strip()
        if not rest or PERIOD_ONLY.fullmatch(rest):
            return UnitLine(unit[1], rest or None)
    period = PERIOD_PREFIX.match(text)
    if period:
        rest = text[period.end():].strip().rstrip('.!?')
        if not rest:
            return UnitLine(None, period[0])
        remaining = [Token(m.start(), m.end(), m[0], m.lastgroup) for m in TOKEN.finditer(rest)]
        unit = _currency_at(remaining, 0)
        if unit is not None and unit[0] == len(remaining):
            return UnitLine(unit[1], period[0])
    return None


def currency_line(text):
    unit = unit_line(text)
    return unit.currency if unit else None


def _whole_line(source, start, end):
    beginning = source.rfind('\n', 0, start) + 1
    following = source.find('\n', end)
    return unit_line(source[beginning:following if following >= 0 else len(source)]) is not None


def _technology_suffix(source, tokens, start, end, has_currency):
    # PHP can modify a technology noun phrase after an already denominated
    # amount. A terminal PHP unit, or one followed by financial grammar, still
    # denotes pesos. This does not turn a bare "500 PHP" into currency-less pay.
    if not has_currency or tokens[start].text != 'PHP' or end >= len(tokens):
        return False
    following = tokens[end]
    if '\n' in source[tokens[end - 1].end:following.start]:
        return False
    if following.kind != 'word':
        return False
    if _currency_at(tokens, end) is not None:
        return False
    head = following.text.rstrip('.').casefold()
    if head == 'and':
        return (_currency_at(tokens, end + 1) is None and end + 2 < len(tokens)
            and tokens[end + 2].text.rstrip('.').casefold() in TECHNOLOGY_HEADS)
    return head in TECHNOLOGY_HEADS


def _amounts(source):
    tokens = [Token(m.start(), m.end(), m[0], m.lastgroup) for m in TOKEN.finditer(source)]
    for index, token in enumerate(tokens):
        if token.kind != 'number':
            continue
        start, end, codes = token.start, token.end, []
        for before in (index - 2, index - 1):
            prefix = _currency_at(tokens, before)
            if prefix is not None and prefix[0] == index:
                start = tokens[before].start
                codes.append(prefix[1])
                break
        following = index + 1
        multiplier = None
        if following < len(tokens):
            unit = tokens[following]
            multiplier = MULTIPLIERS.get(unit.text.rstrip('.').casefold())
            if multiplier:
                end = unit.end
                following += 1
        suffix = _currency_at(tokens, following)
        if suffix is not None and not _technology_suffix(source, tokens, following, suffix[0], bool(codes)):
            unit_end = tokens[suffix[0] - 1].end
            if '\n' not in source[end:tokens[following].start] or _whole_line(source, tokens[following].start, unit_end):
                end = unit_end
                codes.append(suffix[1])
        yield Amount(start, end, Decimal(str(amount(token.text))), multiplier, tuple(codes))


def _normalize(atoms):
    if len(atoms) > 2:
        return None  # An ambiguous chain cannot fall back to one endpoint.
    first, last = atoms[0], atoms[-1]
    first_scale = first.multiplier or 1
    if len(atoms) == 2 and first.multiplier is None and last.multiplier and first.number <= last.number:
        # A trailing unit belongs to the range: 50–80 тыс. / $5–10k.
        # Explicit mixed magnitudes such as $500–1k keep their own scales.
        first_scale = last.multiplier
    minimum = float(first.number * first_scale)
    maximum = float(last.number * (last.multiplier or 1)) if len(atoms) == 2 else None
    if maximum is not None and maximum < minimum:
        return None
    return Price(first.start, last.end, minimum, maximum,
        frozenset(code for atom in atoms for code in atom.currencies))


def prices(source):
    """Keep raw units until the whole range is known; never parse endpoints twice."""
    atoms = list(_amounts(source))
    index = 0
    while index < len(atoms):
        group = [atoms[index]]
        while index + 1 < len(atoms):
            following = atoms[index + 1]
            if following.start < group[-1].end or not RANGE.fullmatch(source[group[-1].end:following.start]):
                break
            group.append(following)
            index += 1
        if value := _normalize(group):
            yield value
        index += 1
