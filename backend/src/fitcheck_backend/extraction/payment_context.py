"""Resolve payment facts by clauses and adjacent labelled value lines."""
from bisect import bisect_left, bisect_right
import re

from .fields import BID_LABEL, UNSUPPORTED_PERIOD
from .payment_amounts import currency_line

NON_HOURLY_PERIOD = re.compile(UNSUPPORTED_PERIOD.pattern + r'|за\s+(?:день|неделю|месяц|год)\b', re.I)
HOURLY_PAYMENT = re.compile(
    r'\bhourly\s+(?:rate|budget|pay|payment)\b|\bhourly(?=\s*:|\s*[$€₽]|\s+\d)'
    r'|per\s+hour|/\s*(?:h\b|hr\b|hour\b|час)|(?:в|за)\s+час|почасов\w*', re.I)
EXCLUDED = re.compile(r'client\s+spend|расходы?\s+клиента|потрачено\s+клиентом|' + BID_LABEL, re.I)
PAYMENT_LABEL = re.compile(
    r'\b(?:hourly|fixed|monthly|weekly|daily|yearly|annual)\s+(?:rate|budget|pay|payment|price|salary)\b'
    r'|\b(?:budget|payment|price|salary)\b|\brate(?=\s*:)|\bhourly(?=\s*:)'
    r'|(?:почасов\w*\s+)?(?:бюджет|ставка|оплата)', re.I)
FACT_LABEL = re.compile(EXCLUDED.pattern + '|' + PAYMENT_LABEL.pattern, re.I)
PAYMENT_PERIOD = rf'(?:per\s+hour|/\s*(?:h|hr|hour|час)|(?:в|за)\s+час|{NON_HOURLY_PERIOD.pattern})'
LABEL_ONLY = re.compile(rf'(?:{FACT_LABEL.pattern}|hourly|rate|pay)(?:\s+{PAYMENT_PERIOD})?\s*:?\s*', re.I)
PERIOD_ONLY = re.compile(rf'{PAYMENT_PERIOD}\s*[.!]?\s*', re.I)
# Preserve decimal separators and the period in currency/statistic abbreviations.
BOUNDARY = re.compile(r'\n|[;!?]|(?<!руб)(?<!avg)[.,](?=\s|$)', re.I)


def context_rules(context):
    return (bool(EXCLUDED.search(context) or NON_HOURLY_PERIOD.search(context)),
        bool(HOURLY_PAYMENT.search(context)), bool(PAYMENT_LABEL.search(context)))


class PaymentContexts:
    def __init__(self, source):
        self.source = source
        self.bounds = sorted({0, len(source), *(m.end() for m in BOUNDARY.finditer(source)),
            *(m.start() for m in FACT_LABEL.finditer(source))})
        self.previous = []
        self.labels, self.periods, self.anchors, self.facts, self.units, self.metadata = {}, {}, {}, {}, {}, {}
        self.currency_anchors = {}
        previous = None
        for index, (start, end) in enumerate(zip(self.bounds, self.bounds[1:])):
            text = source[start:end]
            self.previous.append(previous)
            self.labels[index] = bool(LABEL_ONLY.fullmatch(text.strip()))
            self.periods[index] = bool(PERIOD_ONLY.fullmatch(text.strip()))
            self.units[index] = currency_line(text)
            self.facts[index] = bool(FACT_LABEL.search(text))
            self.metadata[index] = bool(self.labels[index] or self.periods[index] or self.units[index])
            # A new complete label replaces the old label. The split heading
            # "Hourly\nrate:" remains one heading, with an untyped final word.
            complete_fact = self.facts[index] and text.strip().rstrip(':').casefold() != 'rate'
            self.anchors[index] = (self.anchors[previous] if self.metadata[index] and not complete_fact
                and previous is not None and self.metadata[previous] else index)
            self.currency_anchors[index] = (self.currency_anchors[previous] if self.metadata[index]
                and previous is not None and self.metadata[previous] else index)
            if text.strip():
                previous = index
        self.cache = {}
        self.currency_cache = {}

    def rules(self, start, end):
        left = bisect_right(self.bounds, start) - 1
        right = bisect_left(self.bounds, end)
        previous = self.previous[left]
        currency_left = left
        # An isolated label governs the whole following value clause, including
        # prose before an amount. New facts still start a separate clause.
        if previous is not None and self.metadata[previous]:
            currency_left = self.currency_anchors[previous]
            if not self.facts[left]:
                left = self.anchors[previous]
        if right < len(self.bounds) - 1 and (self.periods[right] or self.units[right]):
            right += 1
        key = left, right
        if key not in self.cache:
            self.cache[key] = context_rules(self.source[self.bounds[left]:self.bounds[right]])
        currency_key = currency_left, right
        if currency_key not in self.currency_cache:
            self.currency_cache[currency_key] = frozenset(code for line in
                self.source[self.bounds[currency_left]:self.bounds[right]].splitlines() if (code := currency_line(line)))
        return self.cache[key], self.bounds[left], self.currency_cache[currency_key]

