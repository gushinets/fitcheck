"""Resolve payment facts by clauses and adjacent labelled value lines."""
from bisect import bisect_left, bisect_right
import re

from .fields import BID_LABEL
from .payment_periods import NON_HOURLY_PERIOD, HOURLY_PAYMENT, PAYMENT_PERIOD, PERIOD_ONLY
from .payment_amounts import currency_line

EXCLUDED = re.compile(r'client\s+spend|расходы?\s+клиента|потрачено\s+клиентом|' + BID_LABEL, re.I)
PAYMENT_LABEL = re.compile(
    r'\b(?:hourly|fixed|monthly|weekly|daily|yearly|annual)\s+(?:rate|budget|pay|payment|price|salary)\b'
    r'|\b(?:budget|payment|price|salary)\b|\brate(?=\s*:)|\bhourly(?=\s*:)'
    r'|(?:почасов\w*\s+)?(?:бюджет|ставка|оплата)', re.I)
FACT_LABEL = re.compile(EXCLUDED.pattern + '|' + PAYMENT_LABEL.pattern, re.I)
EXPLICIT_KIND = re.compile(r'\bfixed\b|фиксирован\w*|' + HOURLY_PAYMENT.pattern + '|' + NON_HOURLY_PERIOD.pattern, re.I)
LABEL_ONLY = re.compile(rf'(?:{FACT_LABEL.pattern}|hourly|rate|pay)(?:\s+{PAYMENT_PERIOD})?\s*:?\s*', re.I)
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
        self.owners, self.explicit_kinds, self.blanks = {}, {}, {}
        previous = None
        for index, (start, end) in enumerate(zip(self.bounds, self.bounds[1:])):
            text = source[start:end]
            self.previous.append(previous)
            self.labels[index] = bool(LABEL_ONLY.fullmatch(text.strip()))
            self.periods[index] = bool(PERIOD_ONLY.fullmatch(text.strip()))
            self.units[index] = currency_line(text)
            self.facts[index] = bool(FACT_LABEL.search(text))
            self.explicit_kinds[index] = bool(EXPLICIT_KIND.search(text))
            self.blanks[index] = not text.strip()
            self.metadata[index] = bool(self.labels[index] or self.periods[index] or self.units[index])
            # A new complete label replaces the old label. The split heading
            # "Hourly\nrate:" remains one heading, with an untyped final word.
            complete_fact = self.facts[index] and text.strip().rstrip(':').casefold() != 'rate'
            inherited = previous is not None and self.metadata[previous]
            previous_owner = self.owners[previous] if previous is not None else None
            anonymous_prelude = inherited and previous_owner is None
            self.owners[index] = index if complete_fact else previous_owner if self.metadata[index] or re.search(r'\d', text) else None
            self.anchors[index] = (self.anchors[previous] if self.metadata[index] and inherited
                and (not complete_fact or (anonymous_prelude and not self.explicit_kinds[index])) else index)
            if self.metadata[index] and not complete_fact and not inherited and previous_owner is not None:
                self.anchors[index] = previous_owner
            self.currency_anchors[index] = (self.currency_anchors[previous] if self.metadata[index] and inherited
                and (not complete_fact or anonymous_prelude) else index)
            if text.strip():
                previous = index
        self.cache = {}
        self.currency_cache = {}
        count = len(self.bounds) - 1
        self.affix_ends = list(range(count + 1))
        for index in reversed(range(count)):
            if self.periods[index] or self.units[index] or self.blanks[index]:
                self.affix_ends[index] = self.affix_ends[index + 1]

    def rules(self, start, end):
        left = bisect_right(self.bounds, start) - 1
        right = bisect_left(self.bounds, end)
        previous = self.previous[left]
        currency_left = left
        # An isolated label governs the whole following value clause, including
        # prose before an amount. New facts still start a separate clause.
        if previous is not None and self.metadata[previous]:
            anonymous_prelude = self.owners[previous] is None
            if not self.facts[left] or anonymous_prelude:
                currency_left = self.currency_anchors[previous]
            if not self.facts[left] or (anonymous_prelude and not self.explicit_kinds[left]):
                left = self.anchors[previous]
        right = self.affix_ends[right]
        key = left, right
        if key not in self.cache:
            self.cache[key] = context_rules(self.source[self.bounds[left]:self.bounds[right]])
        currency_key = currency_left, right
        if currency_key not in self.currency_cache:
            self.currency_cache[currency_key] = frozenset(code for line in
                self.source[self.bounds[currency_left]:self.bounds[right]].splitlines() if (code := currency_line(line)))
        return self.cache[key], self.bounds[left], self.currency_cache[currency_key]

