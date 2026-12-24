"""Ground payment in complete amount tokens and explicit payment labels."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from decimal import Decimal
import re
import unicodedata

from .fields import NUMBER, BID_LABEL, UNSUPPORTED_PERIOD, amount, currency

# Every alternative starts with a non-whitespace character. Searching a long
# whitespace run cannot repeatedly backtrack through an optional money prefix.
TOKEN = re.compile(rf'(?P<number>{NUMBER})|(?P<word>[^\W\d_]+\.?)|(?P<symbol>\S)')
RANGE = re.compile(r'\s*(?:[-–—]|to|до)\s*', re.I)
MULTIPLIERS = {'k': 1000, 'тыс': 1000, 'm': 1000000, 'млн': 1000000}
HOURLY_PAYMENT = re.compile(
    r'\bhourly\s+(?:rate|budget|pay|payment)\b|\bhourly(?=\s*:|\s*[$€₽]|\s+\d)'
    r'|per\s+hour|/\s*(?:h\b|hr\b|hour\b|час)|(?:в|за)\s+час|почасов\w*', re.I)
EXCLUDED = re.compile(r'client\s+spend|расходы?\s+клиента|потрачено\s+клиентом|' + BID_LABEL, re.I)
PAYMENT_LABEL = re.compile(
    r'\b(?:hourly|fixed|monthly|weekly|daily)\s+(?:rate|budget|pay|payment|price)\b'
    r'|\b(?:budget|payment|price|salary)\b|\brate(?=\s*:)|\bhourly(?=\s*:)'
    r'|(?:почасов\w*\s+)?(?:бюджет|ставка|оплата)', re.I)
FACT_LABEL = re.compile(EXCLUDED.pattern + '|' + PAYMENT_LABEL.pattern, re.I)
PAYMENT_PERIOD = r'(?:per\s+(?:hour|day|week|month|year)|/\s*(?:h|hr|hour|час)|(?:в|за)\s+(?:час|день|неделю|месяц|год))'
LABEL_ONLY = re.compile(rf'(?:{FACT_LABEL.pattern}|hourly|rate|pay)(?:\s+{PAYMENT_PERIOD})?\s*:?\s*', re.I)
PERIOD_ONLY = re.compile(rf'{PAYMENT_PERIOD}\s*[.!]?\s*', re.I)
AMOUNT_LEAD = re.compile(r'\s*(?:(?:from|starting\s+at|up\s+to|от|до)\b\s*)?', re.I)
# Preserve decimal separators and the period in currency/statistic abbreviations.
BOUNDARY = re.compile(r'\n|[;!?]|(?<!руб)(?<!avg)[.,](?=\s|$)', re.I)


@dataclass(frozen=True)
class _Token:
    start: int
    end: int
    text: str
    kind: str


@dataclass(frozen=True)
class _Amount:
    start: int
    end: int
    value: float
    currencies: tuple[str, ...]


def _currency_at(tokens, index):
    if not 0 <= index < len(tokens):
        return None
    token = tokens[index]
    if token.kind == 'word':
        word = token.text.rstrip('.')
        # Currency-qualified dollar signs are one unit: C$/AU$ are not USD.
        if (index + 1 < len(tokens) and tokens[index + 1].text == '$'
                and (token.end == tokens[index + 1].start or (len(word) == 3 and word.isupper()))
                and word.isascii() and 1 <= len(word) <= 3
                and (word.isupper() or word.upper() in {'US', 'USD', 'CA', 'CAD', 'C', 'AU', 'AUD', 'A', 'NZ', 'NZD', 'HK', 'SG'})):
            return index + 2, word.upper() + '$'
        if currency(word) is not None or (word.isascii() and len(word) == 3 and word.isupper()):
            return index + 1, word
    elif token.kind == 'symbol' and (token.text in {'$', '€', '₽'} or unicodedata.category(token.text) == 'Sc'):
        return index + 1, token.text
    return None


def _amounts(source):
    tokens = [_Token(m.start(), m.end(), m[0], m.lastgroup) for m in TOKEN.finditer(source)]
    for index, token in enumerate(tokens):
        if token.kind != 'number':
            continue
        start, end, currencies = token.start, token.end, []
        # A currency belongs to the amount on its line, not an acronym in the
        # adjacent requirement. Short dollar qualifiers must be contiguous;
        # explicit three-letter codes can also precede a spaced dollar sign.
        for before in (index - 2, index - 1):
            prefix = _currency_at(tokens, before)
            if (prefix is not None and prefix[0] == index
                    and not re.search(r'[\r\n]', source[tokens[before].end:token.start])):
                start = tokens[before].start
                currencies.append(prefix[1])
                break
        value = amount(token.text)
        following = index + 1
        if following < len(tokens):
            unit = tokens[following]
            multiplier = MULTIPLIERS.get(unit.text.rstrip('.').casefold())
            if multiplier and not re.search(r'[\r\n]', source[token.end:unit.start]):
                value = float(Decimal(str(value)) * multiplier)
                end = unit.end
                following += 1
        suffix = _currency_at(tokens, following)
        if suffix is not None and not re.search(r'[\r\n]', source[end:tokens[following].start]):
            end = tokens[suffix[0] - 1].end
            currencies.append(suffix[1])
        yield _Amount(start, end, value, tuple(currencies))


def _prices(source):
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
        yield group
        index += 1


def _context_rules(context):
    return (bool(EXCLUDED.search(context) or UNSUPPORTED_PERIOD.search(context)),
        bool(HOURLY_PAYMENT.search(context)), bool(PAYMENT_LABEL.search(context)))


class _Contexts:
    def __init__(self, source):
        self.source = source
        self.bounds = sorted({0, len(source), *(m.end() for m in BOUNDARY.finditer(source)),
            *(m.start() for m in FACT_LABEL.finditer(source))})
        self.previous = []
        self.labels, self.periods, self.anchors, self.amount_starts = {}, {}, {}, {}
        previous = None
        for index, (start, end) in enumerate(zip(self.bounds, self.bounds[1:])):
            text = source[start:end]
            self.previous.append(previous)
            self.amount_starts[index] = start + AMOUNT_LEAD.match(text).end()
            self.labels[index] = bool(LABEL_ONLY.fullmatch(text.strip()))
            self.periods[index] = bool(PERIOD_ONLY.fullmatch(text.strip()))
            self.anchors[index] = self.anchors[previous] if self.labels[index] and previous is not None and self.labels[previous] else index
            if text.strip():
                previous = index
        self.cache = {}

    def rules(self, start, end):
        left = bisect_right(self.bounds, start) - 1
        right = bisect_left(self.bounds, end)
        previous = self.previous[left]
        # An isolated label applies to the value on the next (possibly blank)
        # line, including excluded statistics such as "Average bid:".
        if previous is not None and self.labels[previous] and start == self.amount_starts[left]:
            left = self.anchors[previous]
        if right < len(self.bounds) - 1 and self.periods[right]:
            right += 1
        key = left, right
        if key not in self.cache:
            self.cache[key] = _context_rules(self.source[self.bounds[left]:self.bounds[right]])
        return self.cache[key], self.bounds[left]


def validate_payment(payment, source):
    if payment is None:
        return
    evidence = list(re.finditer(re.escape(payment.evidence), source))
    if not evidence:
        raise ValueError('Payment evidence must be copied exactly from the task')
    evidence_ends = [match.end() for match in evidence]
    contexts = _Contexts(source)
    for atoms in _prices(source):
        start, end = atoms[0].start, atoms[-1].end
        witness = bisect_right(evidence_ends, start)
        if witness == len(evidence) or evidence[witness].start() >= end or len(atoms) > 2:
            continue
        (excluded, hourly, labelled), context_start = contexts.rules(start, end)
        if excluded or (payment.kind == 'hourly') != hourly:
            continue
        tokens = [token for atom in atoms for token in atom.currencies]
        currencies = [currency(token) if token not in {'US$', 'USD$'} else 'USD' for token in tokens]
        if any(value is None for value in currencies):
            continue
        if set(currencies) != ({payment.currency} if payment.currency else set()):
            continue
        if not tokens and not labelled:
            continue
        minimum = atoms[0].value
        if len(atoms) == 2:
            if (payment.minimum, payment.maximum) == (minimum, atoms[1].value):
                return
            continue
        before = source[max(context_start, start - 60):start]
        upper_only = bool(re.search(r'(?:\bup\s+to|до)\s*[^\d]*$', before, re.I))
        if upper_only:
            if payment.minimum is None and payment.maximum == minimum:
                return
        elif payment.minimum == minimum and payment.maximum in (None, minimum):
            return
    raise ValueError('Payment must preserve a complete source amount, currency and payment period; exclude client statistics')
