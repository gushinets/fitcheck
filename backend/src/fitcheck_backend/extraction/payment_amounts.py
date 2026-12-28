"""Formal monetary tokens and exact arithmetic; no task/payment classification."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from bisect import bisect_left, bisect_right
import re
import unicodedata

from .currency_codes import ISO_CURRENCY_CODES

# The lexer consumes the whole literal, even when its precision is unsupported.
# Validation rejects it rather than exposing fragments as different amounts.
MAX_FRACTIONAL_DIGITS = 3
NUMBER = r"(?:\d+(?:[ \u00a0\u202f\u2009]\d{3}|[.,]\d+)*|[.,]\d+)"
WORD_HYPHENS = "-\u2010\u2011"
WORD = rf"[^\W\d_]+(?:[{re.escape(WORD_HYPHENS)}][^\W\d_]+)*(?:\.(?!\d))?"
TOKEN = re.compile(rf"(?P<number>{NUMBER})|(?P<word>{WORD})|(?P<symbol>\S)")
# Literal unit equivalences only; these do not classify payment purpose/scope.
SCALES = {
    "k": 1000,
    "thousand": 1000,
    "тыс": 1000,
    "тысяча": 1000,
    "тысячи": 1000,
    "тысяч": 1000,
    "m": 1000000,
    "million": 1000000,
    "миллион": 1000000,
    "миллиона": 1000000,
    "миллионов": 1000000,
    "млн": 1000000,
}
QUALIFIERS = {
    "US",
    "USD",
    "C",
    "CA",
    "CAD",
    "A",
    "AU",
    "AUD",
    "NZ",
    "NZD",
    "HK",
    "HKD",
    "SG",
    "SGD",
    "R",
    "BRL",
    "MXN",
    "ARS",
}
# Reserved denomination codes are data, not a model-overridable word role.
RESERVED_DOLLAR_CODES = frozenset(QUALIFIERS & ISO_CURRENCY_CODES)
CONNECTOR = re.compile(r"(?:[-–—]|to|до)", re.I)


@dataclass(frozen=True)
class Token:
    start: int
    end: int
    text: str
    kind: str

    @property
    def word_end(self):
        """Complete word boundary; its terminal period is optional punctuation."""
        return self.end - int(self.kind == "word" and self.text.endswith("."))


def tokens(source):
    return [
        Token(m.start(), m.end(), m[0], m.lastgroup) for m in TOKEN.finditer(source)
    ]


def normalized_number(raw):
    if not re.fullmatch(NUMBER, raw):
        raise ValueError("Cite a complete formal number token")
    compact = raw.translate(str.maketrans("", "", " \u00a0\u202f\u2009"))
    if compact[:2] in ("0.", "0,") and compact[2:].isdigit():
        # A leading-zero fraction is decimal, even when its three digits also
        # fit the grouping shape. Scales apply only after this normalization.
        compact = compact.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", compact):
        compact = compact.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", compact):
        compact = compact.replace(".", "").replace(",", ".")
    else:
        compact = compact.replace(",", ".")
    try:
        value = Decimal(compact)
    except InvalidOperation as error:
        raise ValueError("Invalid monetary number format") from error
    if not value.is_finite() or value < 0:
        raise ValueError("Invalid monetary value")
    if value.as_tuple().exponent < -MAX_FRACTIONAL_DIGITS:
        raise ValueError("Monetary numbers support at most 3 fractional digits before scaling")
    return value


# Literal denomination equivalences, not payment-purpose vocabulary.
CURRENCY_NAMES = {
    "ЕВРО": "EUR",
    "EURO": "EUR",
    "EUROS": "EUR",
    "US DOLLAR": "USD",
    "US DOLLARS": "USD",
    "ДОЛЛАР США": "USD",
    "ДОЛЛАРА США": "USD",
    "ДОЛЛАРОВ США": "USD",
}
CURRENCY_ALIASES = {
    **CURRENCY_NAMES,
    "USD": "USD", "$": "USD", "US$": "USD", "USD$": "USD",
    "EUR": "EUR", "€": "EUR",
    "RUB": "RUB", "РУБ": "RUB", "РУБЛЬ": "RUB", "РУБЛЯ": "RUB",
    "РУБЛЕЙ": "RUB", "₽": "RUB",
}


def normalized_currency(raw):
    unit = " ".join(raw.strip().upper().rstrip(".").split())
    if re.fullmatch(r"(?:US|USD)\s*\$", unit):
        return "USD"
    return CURRENCY_ALIASES.get(unit)


def scale(token):
    return (
        SCALES.get(token.text.rstrip(".").casefold()) if token.kind == "word" else None
    )


def whole_words(source, start, end, numeric_spans=()):
    def word_link(position):
        return (
            0 < position < len(source) - 1
            and source[position] in WORD_HYPHENS
            and source[position - 1].isalpha()
            and source[position + 1].isalpha()
        )

    if (
        source[start].isalnum()
        and start
        and (
            source[start - 1].isalnum()
            or source[start - 1] == "_"
            or word_link(start - 1)
        )
    ):
        if not any(b == start for a, b in numeric_spans):
            raise ValueError("Evidence clips the start of a word")
    if (
        source[end - 1].isalnum()
        and end < len(source)
        and (source[end].isalnum() or source[end] == "_" or word_link(end))
    ):
        if not any(a == end for a, b in numeric_spans):
            raise ValueError("Evidence clips the end of a word")


def formal_unit(token):
    word = token.text.rstrip(".")
    return bool(
        scale(token)
        or token.kind == "symbol"
        and unicodedata.category(token.text) == "Sc"
        or token.kind == "word"
        and (
            normalized_currency(token.text) is not None
            or word.isupper()
            and word in ISO_CURRENCY_CODES
            or word in QUALIFIERS
        )
    )


class SourceNumbers:
    """Index complete tokens/range components once; never search payment meanings."""

    def __init__(self, source, unit_spans=(), selected_range=None, connector_span=None,
                 independent_quantities=(), legacy_quantity_order=True):
        self.source = source
        self.connector_span = connector_span
        self.tokens = tokens(source)
        # Only exact, whole-source-bounded repetitions of model-cited evidence
        # are supplied here. Ignore their unit words, never digits/connectors.
        # This preserves range syntax without interpreting any period wording.
        unit_tokens = set()
        cursor = 0
        for token in self.tokens:
            while cursor < len(unit_spans) and unit_spans[cursor][1] <= token.start:
                cursor += 1
            if cursor < len(unit_spans):
                a, b = unit_spans[cursor]
                if (
                    a <= token.start
                    and token.end <= b
                    and (token.kind == "word" or token.text == "/")
                    and not CONNECTOR.fullmatch(token.text)
                ):
                    unit_tokens.add((token.start, token.end))
        self.numbers = [t for t in self.tokens if t.kind == "number"]
        self.number_starts = [t.start for t in self.numbers]
        self.number_ends = [t.end for t in self.numbers]
        self.nonspace = [0]
        for character in source:
            self.nonspace.append(self.nonspace[-1] + (not character.isspace()))
        self.positions = {(t.start, t.end): i for i, t in enumerate(self.numbers)}
        self.token_positions = {(t.start, t.end): i for i, t in enumerate(self.tokens)}
        # Treat supported compound denominations as one lexical unit, including
        # word + symbol aliases (US$). Their parts cannot interrupt a range.
        self.currency_units = []
        self.currency_words = set()
        self.explicit_currency_units = set()
        for a, b in zip(self.tokens, self.tokens[1:]):
            if (
                a.kind == "word" and b.kind in {"word", "symbol"}
                and normalized_currency(a.text + " " + b.text) is not None
                # Currency normalization accepts all whitespace; source
                # indexing must preserve exactly the same lexical unit.
                and self.nonspace[a.end] == self.nonspace[b.start]
                # Dollar qualifiers do not inherit across physical lines.
                # Multiword currency names retain their existing wrapping.
                and (b.kind == "word" or not any(
                    newline in source[a.end:b.start] for newline in ("\n", "\r")
                ))
            ):
                self.currency_units.append(
                    Token(a.start, b.end, source[a.start : b.end], "word")
                )
                self.currency_words.update(((a.start, a.end), (b.start, b.end)))
                if b.text == "$" and not self.dollar_qualifier(a, b):
                    # Ambiguous spaced compounds aid range indexing, but only
                    # the selected amount can make their complete quote mandatory.
                    self.explicit_currency_units.add((a.start, b.end))
        # ATX heading prefixes use 1–6 hashes, at most three leading spaces,
        # and horizontal whitespace before their numeric content. They are
        # formatting syntax, unlike an attached #1 or an inline task marker.
        heading_markers = {
            match.end(1) - 1
            for match in re.finditer(
                r"(?:\A|[\r\n]) {0,3}(#{1,6})[ \t]+(?=\d|[.,]\d)", source
            )
        }
        self.identifier_numbers = set()
        for i, number in enumerate(self.numbers):
            position = self.token_positions[(number.start, number.end)]
            if position:
                marker = self.tokens[position - 1]
                if (
                    marker.text in {"№", "#"}
                    and marker.start not in heading_markers
                    and self.nonspace[marker.end] == self.nonspace[number.start]
                ):
                    self.identifier_numbers.add(i)
        # A scale is part of the numeric literal for unit attachment, so the
        # currency after 900k cannot be detached from that number.
        self.attachment_ends = []
        for number in self.numbers:
            end = number.end
            following = self.token_positions[(number.start, number.end)] + 1
            if following < len(self.tokens):
                unit = self.tokens[following]
                if (
                    scale(unit)
                    and self.nonspace[end] == self.nonspace[unit.start]
                    and (
                        unit.end == len(source)
                        or not (source[unit.end].isalnum() or source[unit.end] == "_")
                    )
                ):
                    end = unit.end
            self.attachment_ends.append(end)
        independent_starts = self._independent_quantity_starts(independent_quantities)
        # Retain only fully validated quantity numbers for explicit currency
        # evidence. Mandatory-unit discovery must never exclude these owners.
        self.independent_numbers = {
            i for i, number in enumerate(self.numbers)
            if any(start <= number.start and number.end <= end
                   for start, end in independent_quantities)
        }
        # A matched denomination's delimiters are part of that unit, just as
        # in proof coverage. Unrelated or incomplete groups remain syntax.
        currency_delimiters = set()
        for unit in self.tokens + self.currency_units:
            if normalized_currency(unit.text) is not None:
                left, right = self.currency_attachment_span(unit.start, unit.end)
                if left < unit.start and unit.end < right:
                    currency_delimiters.update((left, right - 1))
        self.groups = list(range(len(self.numbers)))
        self.range_dash_positions = set()
        for i in range(1, len(self.numbers)):
            # The number sign denotes an identifier, not a monetary endpoint.
            if i - 1 in self.identifier_numbers or i in self.identifier_numbers:
                continue
            a, b = self.numbers[i - 1 : i + 1]
            between = self.tokens[
                self.token_positions[(a.start, a.end)] + 1 : self.token_positions[
                    (b.start, b.end)
                ]
            ]
            residual = []
            cursor = 0
            while cursor < len(between):
                t = between[cursor]
                # Dimensional notation is syntax only: /h, /item, /day all
                # preserve a range. This does not classify the payment period.
                if (
                    t.text == "/"
                    and cursor + 1 < len(between)
                    and between[cursor + 1].kind == "word"
                ):
                    cursor += 2
                    continue
                if (
                    not formal_unit(t)
                    and (t.start, t.end) not in unit_tokens
                    and (t.start, t.end) not in self.currency_words
                    and t.start not in currency_delimiters
                ):
                    residual.append(t)
                cursor += 1
            declared = bool(
                residual
                and selected_range is not None
                and connector_span is not None
                and selected_range[0] <= a.start
                and b.end <= selected_range[1]
                and a.end <= connector_span[0]
                and connector_span[1] <= b.start
                and all(
                    connector_span[0] <= t.start and t.end <= connector_span[1]
                    for t in residual
                )
            )
            if declared or len(residual) == 1 and CONNECTOR.fullmatch(residual[0].text):
                separator = residual[0]
                gap = source[a.end : separator.start]
                line_break = max(gap.rfind("\n"), gap.rfind("\r"))
                # This layout can be a list item or a wrapped range. Only a
                # model-selected range quote containing both complete numbers
                # may join it; unit evidence alone must not extend a single pay.
                if (
                    separator.text == "-"
                    and line_break >= 0
                    and not gap[line_break + 1 :].strip(" \t")
                    and source[separator.end : separator.end + 1] in (" ", "\t")
                ):
                    if selected_range is None or not (
                        selected_range[0] <= a.start and b.end <= selected_range[1]
                    ):
                        continue
                # A word after a compact two-bound pair cannot make its
                # upper bound optional. A following two-bound quantity may
                # instead start after the separator, even without whitespace.
                complete_left = self.groups[i - 1] != i - 1
                compact = (
                    # A compact pair is mandatory; an additional uncited
                    # quantity must not grow it into a three-bound range.
                    not complete_left
                    and self._compact_connector(separator)
                )
                position = self.token_positions[(b.start, b.end)]
                prefix = self.tokens[position - 1]
                currency_prefixed = (
                    prefix.start >= separator.end
                    and (
                        formal_unit(prefix)
                        or (prefix.start, prefix.end) in self.currency_words
                    )
                    and not scale(prefix)
                    and self.nonspace[prefix.end] == self.nonspace[b.start]
                )
                selected = selected_range is not None and (
                    selected_range[0] <= a.start and b.end <= selected_range[1]
                )
                # Across an otherwise ambiguous separator, association stays
                # with the supplied proof. Newlines do not change unit identity.
                canonical_word_range = (
                    not complete_left
                    and separator.kind == "word"
                    and CONNECTOR.fullmatch(separator.text)
                )
                # Literal nonpayment evidence resolves an ambiguous relation
                # before its default range link. Explicit money still wins.
                if (
                    not (currency_prefixed or selected)
                    and (separator.text == "—" or canonical_word_range)
                    and b.start in independent_starts
                    and self.attachment_ends[i] == b.end
                ):
                    continue
                if not (currency_prefixed or selected or canonical_word_range):
                    quantity_size = self._uncited_quantity_size(
                        i, unit_tokens, require_compact_range=compact
                    )
                    if quantity_size and (
                        not compact
                        or quantity_size == 2
                        or legacy_quantity_order and self._descending_unscaled_pair(i)
                    ):
                        continue
                self.groups[i] = self.groups[i - 1]
                # Parentheses may group positive endpoints around a binary
                # dash; another operator before that dash makes it unary.
                operators = [t for t in residual if t.text not in "()[]{}"]
                if len(operators) == 1 and operators[0].text == "-":
                    self.range_dash_positions.add(operators[0].start)
        self.members = {}
        for i, group in enumerate(self.groups):
            self.members.setdefault(group, []).append(i)
        # Track lexical sign scope in the full source, independently of any
        # model quote. A clipped quote cannot erase a surrounding negative group.
        self.negative_group_numbers = set()
        enclosures = []
        brackets = {"(": ")", "[": "]", "{": "}"}
        for position, token in enumerate(self.tokens):
            if token.text in brackets:
                negative = self._negative_prefix(position) or (
                    bool(enclosures) and enclosures[-1][1]
                )
                enclosures.append((brackets[token.text], negative))
            elif enclosures and token.text == enclosures[-1][0]:
                enclosures.pop()
            elif token.kind == "number" and enclosures and enclosures[-1][1]:
                self.negative_group_numbers.add((token.start, token.end))

    def _independent_quantity_starts(self, spans):
        starts = set()
        for start, end in spans:
            quoted = [t for t in self.tokens if start <= t.start and t.word_end <= end]
            if (
                len(quoted) not in (2, 4)
                or quoted[0].start != start
                or not (quoted[-1].word_end <= end <= quoted[-1].end)
                or quoted[0].kind != "number"
                or not (quoted[-1].kind == "word" or quoted[-1].text == "%")
                or formal_unit(quoted[-1])
                or CONNECTOR.fullmatch(quoted[-1].text)
                or (len(quoted) == 4 and not (
                    CONNECTOR.fullmatch(quoted[1].text) and quoted[2].kind == "number"
                ))
            ):
                raise ValueError("Cite a complete independent quantity and its nonmonetary unit")
            starts.add(start)
        return starts

    def _descending_unscaled_pair(self, index):
        # Only plain literals have model-independent ordering here. A scale's
        # scope must stay with the proof; do not infer it from adjacent prose.
        a, b = self.numbers[index - 1 : index + 1]
        if self.attachment_ends[index - 1 : index + 1] != [a.end, b.end]:
            return False
        try:
            return normalized_number(a.text) > normalized_number(b.text)
        except ValueError:
            return False  # An unnormalizable literal cannot prove ordering.

    def _compact_connector(self, token):
        return (
            token.text in "-–—"
            and not self.source[token.start - 1].isspace()
            and not self.source[token.end].isspace()
        )

    def _uncited_quantity_size(self, index, cited_units, *, require_compact_range=False):
        # Return 0, 1 or 2 bounds followed by an uncited unit. Keeping the
        # arity lets a compact monetary pair stay mandatory while a separate
        # quantity range can begin after it. No unit meaning is interpreted.
        for endpoint in (index, index + 1):
            if endpoint >= len(self.numbers):
                return 0
            number = self.numbers[endpoint]
            end = self.attachment_ends[endpoint]
            following = self.token_positions[(number.start, number.end)] + 1
            following += end > number.end
            if following >= len(self.tokens):
                return 0
            unit = self.tokens[following]
            if endpoint == index and index + 1 < len(self.numbers):
                other = self.numbers[index + 1]
                # Adjacent operator/number tokens exclude an intervening
                # currency prefix; known currency suffixes stay formal below.
                if (
                    CONNECTOR.fullmatch(unit.text)
                    and following + 1 == self.token_positions[(other.start, other.end)]
                ):
                    # A looser delimiter cannot move a compact monetary upper
                    # bound into the following quantity. Compare source layout
                    # with the same rule used for the original compact pair.
                    if require_compact_range and not self._compact_connector(unit):
                        return 0
                    continue
            if (
                unit.text in WORD_HYPHENS
                and unit.start == end
                and following + 1 < len(self.tokens)
                and self.tokens[following + 1].start == unit.end
            ):
                unit = self.tokens[following + 1]
            elif self.nonspace[end] != self.nonspace[unit.start]:
                return 0
            uncited = unit.text == "%" or (
                unit.kind == "word"
                and not formal_unit(unit)
                and (unit.start, unit.end) not in cited_units
                and (unit.start, unit.end) not in self.currency_words
                and not CONNECTOR.fullmatch(unit.text)
            )
            return endpoint - index + 1 if uncited else 0
        return 0

    def _negative_prefix(self, position):
        boundary = self.tokens[position].start
        prefix = position - 1
        while prefix >= 0:
            previous = self.tokens[prefix]
            if (
                not (
                    formal_unit(previous)
                    or (previous.start, previous.end) in self.currency_words
                )
                or self.nonspace[previous.end] != self.nonspace[boundary]
            ):
                break
            boundary = previous.start
            prefix -= 1
        if prefix < 0:
            return False
        sign = self.tokens[prefix]
        claimed_connector = self.connector_span is not None and (
            self.connector_span[0] <= sign.start and sign.end <= self.connector_span[1]
        )
        return (
            sign.text in "-−"
            and (sign.text == "−" or sign.end == boundary or claimed_connector)
            and self.nonspace[sign.end] == self.nonspace[boundary]
            and (sign.text == "−" or sign.start not in self.range_dash_positions)
        )

    def component(self, spans):
        indices = []
        for start, end in spans:
            if (start, end) not in self.positions:
                raise ValueError("Number proof is not a complete source token")
            i = self.positions[(start, end)]
            if i in self.identifier_numbers:
                raise ValueError("A number-sign identifier is not a monetary token")
            token = self.numbers[i]
            if (start, end) in self.negative_group_numbers or self._negative_prefix(
                self.token_positions[(start, end)]
            ):
                raise ValueError(
                    "Negative amounts cannot be clipped to positive tokens"
                )
            if token.end < len(self.source) and self.source[token.end].isdigit():
                raise ValueError("Number proof clips a larger number")
            if token.start and self.source[token.start - 1].isdigit():
                raise ValueError("Number proof clips a larger number")
            indices.append(i)
        if not indices or any(
            self.groups[i] != self.groups[indices[0]] for i in indices
        ):
            raise ValueError(
                "Number proofs must belong to one formal amount expression"
            )
        if indices != self.members[self.groups[indices[0]]]:
            raise ValueError("Preserve every endpoint of the complete source range")
        return set(indices)

    def adjacent_numbers(self, start, end, *, same_line=False):
        def whitespace_only(a, b):
            return self.nonspace[a] == self.nonspace[b] and (
                not same_line
                or (
                    self.source.find("\n", a, b) < 0
                    and self.source.find("\r", a, b) < 0
                )
            )

        result = set()
        after = bisect_left(self.number_starts, end)
        if after < len(self.numbers) and whitespace_only(
            end, self.numbers[after].start
        ):
            result.add(after)
        for ends in (self.number_ends, self.attachment_ends):
            before = bisect_right(ends, start) - 1
            if before >= 0 and whitespace_only(ends[before], start):
                result.add(before)
        return result

    def currency_unit_span(self, start, end):
        """Canonical literal unit bounds, without quote padding or a lost dot."""
        literal = self.source[start:end]
        start += len(literal) - len(literal.lstrip())
        end -= len(literal) - len(literal.rstrip())
        if (self.source[end - 1:end] != "." and self.source[end:end + 1] == "."
                and not self.source[end + 1:end + 2].isdigit()):
            end += 1
        return start, end

    def currency_attachment_span(self, start, end):
        """Use a complete parenthesized denomination for literal ownership."""
        start, end = self.currency_unit_span(start, end)
        left, right = start, end
        while left and self.source[left - 1].isspace():
            left -= 1
        while right < len(self.source) and self.source[right].isspace():
            right += 1
        if left and self.source[left - 1] == "(" and self.source[right:right + 1] == ")":
            return left - 1, right + 1
        return start, end

    def currency_number_owners(self, start, end, *, same_line=False, prefix_owner=None,
                               excluded_numbers=frozenset()):
        start, end = self.currency_unit_span(start, end)
        unit_start, unit_end = self.currency_attachment_span(start, end)
        # A same-line neighbor takes precedence over unrelated values across
        # a line break. Cross-line evidence is considered only without one.
        attached = self.adjacent_numbers(unit_start, unit_end, same_line=True)
        # Literal adjacency is monetary syntax, not a model-overridable role:
        # a quantity declaration cannot detach the currency in €900 or 900€.
        compact_owners = {i for i in attached if self.numbers[i].start == unit_end
                          or self.attachment_ends[i] == unit_start}
        excluded_numbers = excluded_numbers - compact_owners
        attached -= excluded_numbers
        if not attached and not same_line:
            attached = self.adjacent_numbers(unit_start, unit_end) - excluded_numbers
        preceding = {i for i in attached if self.numbers[i].end <= unit_start}
        if preceding:
            compact_suffix = {i for i in preceding if self.attachment_ends[i] == unit_start}
            if compact_suffix:
                return compact_suffix  # A spaced prefix proof cannot steal 900€.
            closed = (
                (unit_start, unit_end) != (start, end)
                or self.source[end - 1:end] == "."
            )
            if not closed:
                # The complete amount quote can explicitly select a prefix.
                if prefix_owner in attached and self.numbers[prefix_owner].start >= unit_end:
                    return {prefix_owner}
                compact = {i for i in attached if self.numbers[i].start == unit_end}
                if compact and all(self.attachment_ends[i] != unit_start for i in preceding):
                    return compact
            # A suffix belongs to its preceding literal, even before another
            # number. That following quantity cannot waive required currency.
            return preceding
        return attached

    def dollar_qualifier(self, before, dollar):
        """Existing literal qualification rule, shared by proof and unit checks."""
        word = before.text.rstrip(".")
        gap = self.source[before.end:dollar.start]
        return "\n" not in gap and "\r" not in gap and (
            word.upper() in RESERVED_DOLLAR_CODES
            or (not gap and word.isascii() and len(word) <= 3)
            or (word.isupper() and word != "A"
                and (word in ISO_CURRENCY_CODES or word in QUALIFIERS))
        )

    def currency_token(self, start, end, selected, *, amount_span=None):
        whole_words(
            self.source,
            start,
            end,
            [(self.numbers[i].start, self.numbers[i].end) for i in selected],
        )
        # Currency evidence cannot be a fragment of a literal qualified dollar.
        for i, t in enumerate(self.tokens):
            if t.text != "$" or not (start <= t.start < end):
                continue
            if i and self.tokens[i - 1].kind == "word":
                before = self.tokens[i - 1]
                # A scale attached to a selected number is numeric syntax,
                # not a dollar qualifier. Its proof and arithmetic are still
                # required by amount validation; other prefixes remain intact.
                if scale(before) and i >= 2:
                    number = self.tokens[i - 2]
                    index = self.positions.get((number.start, number.end))
                    if index in selected and self.attachment_ends[index] == before.end:
                        continue
                if self.dollar_qualifier(before, t) and start > before.start:
                    raise ValueError(
                        "Cite the complete qualified currency unit, not its dollar fragment"
                    )
        # Do not borrow the currency attached to another independent number.
        first = min(selected)
        prefix_owner = first if (
            amount_span is not None
            and amount_span[0] <= start
            and end <= min(amount_span[1], self.numbers[first].start)
        ) else None
        attached = self.currency_number_owners(
            start, end, prefix_owner=prefix_owner, excluded_numbers=self.independent_numbers,
        )
        if not attached:
            # Removing every candidate cannot invent a link to distant money.
            # Retain the original owner for the foreign-currency rejection.
            attached = self.currency_number_owners(start, end, prefix_owner=prefix_owner)
        if attached and not attached.intersection(selected):
            raise ValueError(
                "Currency evidence belongs to a different numeric expression"
            )

    def required_units(self, start, end, numeric_spans, *, non_currency_spans=()):
        required = []
        selected = {self.positions[pair] for pair in numeric_spans}
        non_currency_tokens = set()
        for a, b in non_currency_spans:
            position = self.token_positions.get((a, b))
            if position is None and self.source[b : b + 1] == ".":
                position = self.token_positions.get((a, b + 1))
            if position is None:
                raise ValueError("Non-currency evidence must cite one complete source code")
            token = self.tokens[position]
            code = token.text.rstrip(".").upper()
            if (token.kind != "word" or code not in ISO_CURRENCY_CODES
                    or normalized_currency(token.text) is not None):
                raise ValueError("Only unsupported ISO word codes can have a non-currency role")
            if code in RESERVED_DOLLAR_CODES:
                raise ValueError("A reserved dollar denomination cannot have a non-currency role")
            gap = self.source[end:a]
            if (a < end or self.nonspace[end] != self.nonspace[a]
                    or "\n" in gap or "\r" in gap):
                raise ValueError("Non-currency code must immediately follow this amount on the same line")
            non_currency_tokens.add((token.start, token.end))
        dollar_amount = any(
            token.text == "$" and self.adjacent_numbers(token.start, token.end) & selected
            for token in self.tokens
        )
        for token in self.tokens + self.currency_units:
            if (token.start, token.end) in non_currency_tokens:
                continue  # The model declares the role; this method checks only the literal link.
            symbol = token.kind == "symbol" and unicodedata.category(token.text) == "Sc"
            # A line/clause-delimited ISO suffix completes a dollar denomination.
            # An ISO-looking word directly followed by prose can be a technology;
            # do not classify that meaning or inherit a code across lines.
            terminal_code = False
            word = token.text.rstrip(".")
            if dollar_amount and token.kind == "word" and word.upper() in RESERVED_DOLLAR_CODES:
                terminal_code = True
            elif dollar_amount and token.kind == "word" and word.isupper() and word in ISO_CURRENCY_CODES:
                following = self.token_positions[(token.start, token.end)] + 1
                terminal_code = (
                    token.text.endswith(".")
                    or following == len(self.tokens)
                    or self.tokens[following].text in {",", ";"}
                    or any(
                        newline in self.source[token.end : self.tokens[following].start]
                        for newline in ("\n", "\r")
                    )
                )
            currency_unit = symbol or normalized_currency(token.text) is not None or terminal_code
            multiplier = scale(token)
            if not currency_unit and not multiplier:
                continue
            inside = start <= token.start and token.end <= end
            if not inside and (token.start, token.end) in self.explicit_currency_units:
                continue  # Raw dollar evidence is still required below.
            # A currency unit on another line may be a requirement/label; only
            # explicit model evidence assigns its ownership across that line.
            if currency_unit:
                first = min(selected)
                prefix_owner = first if inside and token.end <= self.numbers[first].start else None
                attached = self.currency_number_owners(
                    token.start, token.end, same_line=not inside, prefix_owner=prefix_owner,
                )
            else:
                attached = self.adjacent_numbers(token.start, token.end)
            if multiplier:
                owner = bisect_right(self.number_ends, token.start) - 1
                if owner >= 0 and self.attachment_ends[owner] == token.end:
                    if inside and owner not in selected:
                        raise ValueError("A multiplier belongs to its preceding numeric literal")
                    # A suffix already owned by a preceding literal cannot
                    # become the next number's prefix across whitespace.
                    attached = {owner}
            adjacent = bool(attached.intersection(selected))
            if inside or adjacent:
                required.append(token)
        return required
