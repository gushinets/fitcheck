"""Ground AI payment fields in the complete source amount and its own clause."""
from bisect import bisect_right
import re

from .fields import MONEY, LABEL, BID_LABEL, UNSUPPORTED_PERIOD, amount, currency

EXPLICIT_HOURLY = re.compile(
    r'\bhourly\b|per\s+hour|/\s*(?:h\b|hr\b|hour\b|час)'
    r'|(?:в|за)\s+час|почасов\w*', re.I)
FIXED = re.compile(r'\bfixed\b|фиксирован\w*', re.I)
HOURLY_PAYMENT = re.compile(
    r'\bhourly\s+(?:rate|budget|pay|payment)\b|per\s+hour'
    r'|/\s*(?:h\b|hr\b|hour\b|час)|(?:в|за)\s+час|почасов\w*', re.I)
EXCLUDED = re.compile(r'client\s+spend|расходы?\s+клиента|потрачено\s+клиентом|' + BID_LABEL, re.I)
# Decimal separators and grouped numbers are not sentence boundaries.
BOUNDARY = re.compile(r'\n|[;!?]|[.,](?=\s|$)')


def _context_rules(context):
    hourly = bool(EXPLICIT_HOURLY.search(context))
    if FIXED.search(context) and not HOURLY_PAYMENT.search(context):
        hourly = False
    return (bool(EXCLUDED.search(context) or UNSUPPORTED_PERIOD.search(context)),
        hourly, bool(LABEL.search(context)))


def validate_payment(payment, source):
    if payment is None:
        return
    # Quote occurrences are intervals, not repeated copies of a whole source line.
    evidence = list(re.finditer(re.escape(payment.evidence), source))
    if not evidence:
        raise ValueError('Payment evidence must be copied exactly from the task')
    evidence_ends = [match.end() for match in evidence]
    boundaries = [0] + [match.end() for match in BOUNDARY.finditer(source)]
    rules = {}
    for match in MONEY.finditer(source):
        start = match.start('min')
        witness = bisect_right(evidence_ends, match.start())
        if witness == len(evidence) or evidence[witness].start() >= match.end():
            continue
        index = bisect_right(boundaries, start) - 1
        if index not in rules:
            stop = boundaries[index + 1] if index + 1 < len(boundaries) else len(source)
            rules[index] = _context_rules(source[boundaries[index]:stop])
        excluded, hourly, labelled = rules[index]
        if excluded or (payment.kind == 'hourly') != hourly:
            continue
        tokens = [match[key] for key in ('prefix', 'second', 'suffix') if match[key]]
        currencies = [currency(token) for token in tokens]
        # Unsupported codes (e.g. CAD) remain distinct from an absent currency.
        if any(value is None for value in currencies):
            continue
        if set(currencies) != ({payment.currency} if payment.currency else set()):
            continue
        if not tokens and not labelled:
            continue
        minimum = amount(match['min'])
        maximum = amount(match['max']) if match['max'] else None
        # A cropped quote is checked against the complete range from the source.
        if maximum is not None:
            if (payment.minimum, payment.maximum) == (minimum, maximum):
                return
            continue
        before = source[max(boundaries[index], start - 60):start]
        upper_only = bool(re.search(r'(?:\bup\s+to|до)\s*[^\d]*$', before, re.I))
        if upper_only:
            if payment.minimum is None and payment.maximum == minimum:
                return
        elif payment.minimum == minimum and payment.maximum in (None, minimum):
            return
    raise ValueError('Payment must preserve a complete source amount, currency and payment period; exclude client statistics')
