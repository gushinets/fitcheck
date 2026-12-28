"""Validate model-selected evidence and arithmetic, never natural-language roles."""

from decimal import Decimal
import re
from typing import Annotated, Literal

from pydantic import Field, StrictInt, StringConstraints, model_validator
from ..contracts.domain import DTO, Currency, number
from .payment_amounts import (
    TOKEN,
    SCALES,
    SourceNumbers,
    normalized_number,
    normalized_currency,
    whole_words,
    scale,
)

RawText = Annotated[
    str, StringConstraints(strict=True, min_length=1, max_length=2000, pattern=r"\S")
]
Index = Annotated[StrictInt, Field(ge=0, le=20000)]


class Quote(DTO):
    text: RawText
    occurrence: Index


class NumberProof(DTO):
    token: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=80)]
    multiplier_index: Annotated[StrictInt, Field(ge=0, le=3)] | None


class PeriodProof(DTO):
    unit: Literal["hour", "project", "unspecified"]
    quote: Quote | None


class PaymentProof(DTO):
    context: Quote
    amount: Quote
    numbers: Annotated[list[NumberProof], Field(min_length=1, max_length=2)]
    currencies: Annotated[list[Quote], Field(max_length=4)]
    period: PeriodProof
    shape: Literal["single", "range", "minimum", "maximum"]
    range_connector: Quote | None = None
    independent_quantities: Annotated[list[Quote], Field(max_length=4)] = Field(default_factory=list)
    non_currency_codes: Annotated[list[Quote], Field(max_length=4)] = Field(default_factory=list)


class Payment(DTO):
    kind: Literal["fixed", "hourly"]
    minimum: number(100_000_000) | None
    maximum: number(100_000_000) | None
    currency: Currency | None
    proof: PaymentProof

    @model_validator(mode="after")
    def valid_range(self):
        if self.minimum is None and self.maximum is None:
            raise ValueError("Payment requires an amount")
        if (
            self.minimum is not None
            and self.maximum is not None
            and self.maximum < self.minimum
        ):
            raise ValueError("Payment range must be ordered")
        if (
            self.kind == "hourly"
            and max(self.minimum or 0, self.maximum or 0) > 100_000
        ):
            raise ValueError("Hourly rate is too large")
        if (self.kind == "hourly") != (self.proof.period.unit == "hour"):
            raise ValueError("Payment kind contradicts its declared period")
        if self.proof.period.unit == "hour" and self.proof.period.quote is None:
            raise ValueError("Hourly pay requires literal period evidence")
        if (
            self.proof.period.unit == "unspecified"
            and self.proof.period.quote is not None
        ):
            raise ValueError("An unspecified period cannot have a claimed period quote")
        return self


def locate(quote, source):
    start = 0
    for _ in range(quote.occurrence + 1):
        found = source.find(quote.text, start)
        if found < 0:
            raise ValueError(
                "Evidence must identify an exact non-overlapping occurrence in its linked source"
            )
        start = found + len(quote.text)
    return found, found + len(quote.text)


def validate_payment(payment, source):
    if payment is None:
        return
    p = payment.proof
    context_start, _ = locate(p.context, source)
    left, right = locate(p.amount, p.context.text)
    amount_start, amount_end = context_start + left, context_start + right
    raw = p.amount.text
    period_spans = []
    if p.period.quote is not None:
        a, b = locate(p.period.quote, p.context.text)
        whole_words(source, context_start + a, context_start + b)
        for match in re.finditer(re.escape(p.period.quote.text), source):
            try:
                whole_words(source, match.start(), match.end())
            except ValueError:
                continue  # An unrelated substring is not a repeated whole unit.
            period_spans.append((match.start(), match.end()))
    ts = list(TOKEN.finditer(raw))
    nums = [t for t in ts if t.lastgroup == "number"]
    units = [
        t for t in ts if t.lastgroup == "word" and t[0].rstrip(".").casefold() in SCALES
    ]
    unit_positions = {unit.start(): index for index, unit in enumerate(units)}
    attached_units = {
        number.end(): unit_positions[unit.start()]
        for number, unit in zip(ts, ts[1:])
        if number.lastgroup == "number" and unit.start() in unit_positions
    }
    if len(nums) != len(p.numbers):
        raise ValueError(
            "Provide one proof for every numeric token in the amount expression"
        )
    spans = [(amount_start + t.start(), amount_start + t.end()) for t in nums]
    connector_span = None
    if p.range_connector is not None:
        if p.shape != "range" or len(nums) != 2:
            raise ValueError("A declared connector requires both range endpoints")
        a, b = locate(p.range_connector, p.context.text)
        a, b = context_start + a, context_start + b
        whole_words(source, a, b)
        if not (spans[0][1] <= a < b <= spans[1][0]):
            raise ValueError("Range connector must lie between its cited endpoints")
        connector_span = (a, b)
    independent_spans = []
    for quote in p.independent_quantities:
        a, b = locate(quote, p.context.text)
        a, b = context_start + a, context_start + b
        whole_words(source, a, b)
        if a < amount_end or any(a < y and x < b for x, y in period_spans):
            raise ValueError("Independent quantity must be outside payment evidence")
        independent_spans.append((a, b))
    non_currency_spans = []
    for quote in p.non_currency_codes:
        a, b = locate(quote, p.context.text)
        a, b = context_start + a, context_start + b
        whole_words(source, a, b)
        if a < amount_end or any(a < y and x < b for x, y in period_spans):
            raise ValueError("Non-currency code evidence must be outside payment and period evidence")
        non_currency_spans.append((a, b))
    indexed = SourceNumbers(
        source,
        period_spans,
        selected_range=(amount_start, amount_end) if p.shape == "range" else None,
        connector_span=connector_span,
        independent_quantities=independent_spans,
        legacy_quantity_order="independent_quantities" not in p.model_fields_set,
    )
    selected = indexed.component(spans)
    values = []
    used = set()
    covered = []
    for token, binding in zip(nums, p.numbers):
        if token[0] != binding.token:
            raise ValueError(
                "Raw numeric proofs must preserve token order and exact text"
            )
        attached = attached_units.get(token.end())
        if attached is not None and binding.multiplier_index != attached:
            raise ValueError("An attached multiplier must remain linked to its own number")
        value = normalized_number(binding.token)
        if binding.multiplier_index is not None:
            if binding.multiplier_index >= len(units):
                raise ValueError("Multiplier link is missing")
            unit = units[binding.multiplier_index]
            used.add(binding.multiplier_index)
            value *= SCALES[unit[0].rstrip(".").casefold()]
        values.append(value)
        covered.append((token.start(), token.end()))
    if used != set(range(len(units))):
        raise ValueError("Every source multiplier must be explicitly assigned")
    for unit in units:
        whole_words(
            source, amount_start + unit.start(), amount_start + unit.end(), spans
        )
    covered += [(t.start(), t.end()) for t in units]
    currency_spans = []
    for quote in p.currencies:
        a, b = locate(quote, p.context.text)
        a += context_start
        b += context_start
        indexed.currency_token(a, b, selected, amount_span=(amount_start, amount_end))
        if (
            normalized_currency(quote.text) != payment.currency
            or payment.currency is None
        ):
            raise ValueError("Currency must match its supported literal designation")
        # A denomination's terminal dot is orthographic punctuation: its
        # presence in either exact quote must not change currency coverage.
        unit_end = a + len(quote.text.rstrip("."))
        # A dot followed by digits starts a number, not currency punctuation.
        terminal_dot = (
            source[unit_end : unit_end + 1] == "."
            and not source[unit_end + 1 : unit_end + 2].isdigit()
        )
        coverage_end = max(b, unit_end + terminal_dot)
        currency_spans.append((a, coverage_end))
        if amount_start <= a and unit_end <= amount_end:
            covered.append(
                (a - amount_start, min(coverage_end, amount_end) - amount_start)
            )
            enclosed_start, enclosed_end = indexed.currency_attachment_span(a, coverage_end)
            if amount_start <= enclosed_start and enclosed_end <= amount_end:
                covered.append((enclosed_start - amount_start, enclosed_end - amount_start))
    if bool(p.currencies) != (payment.currency is not None):
        raise ValueError("Currency requires literal linked evidence")
    for a, b in spans:
        if (
            a
            and (source[a - 1].isalpha() or source[a - 1] == "_")
            and not any(y == a for x, y in currency_spans)
        ):
            raise ValueError("Number proof is inside an alphanumeric identifier")
        if b < len(source) and (source[b].isalpha() or source[b] == "_"):
            if not any(x == b for x, y in currency_spans) and not any(
                amount_start + t.start() == b for t in units
            ):
                raise ValueError("Number proof is inside an alphanumeric identifier")
    for token in indexed.required_units(
        amount_start, amount_end, spans, non_currency_spans=non_currency_spans
    ):
        if scale(token):
            if not (amount_start <= token.start and token.word_end <= amount_end):
                raise ValueError("Do not omit an adjacent amount multiplier")
        elif not any(a <= token.start and token.end <= b for a, b in currency_spans):
            raise ValueError(
                "Do not omit a literal currency unit belonging to the amount"
            )
    for a, b in period_spans:
        if amount_start <= a and b <= amount_end:
            covered.append((a - amount_start, b - amount_start))
    pieces = []
    cursor = 0
    for a, b in sorted(covered):
        # Consume the union of evidence intervals, including a longer quote
        # that overlaps a previously consumed currency/number interval.
        if a > cursor:
            pieces.append(raw[cursor:a])
        cursor = max(cursor, b)
    pieces.append(raw[cursor:])
    residual = "".join(pieces).strip()
    if len(nums) == 2:
        if p.range_connector is not None:
            if residual != p.range_connector.text.strip():
                raise ValueError("Residual range syntax must equal its cited connector")
        elif not re.fullmatch(r"(?:[-–—]|to|до)", residual, re.I):
            raise ValueError("Cite one complete formal range expression")
    elif not re.fullmatch(r"(?:(?:from|up\s+to|от|до)\s*)?", residual, re.I):
        raise ValueError(
            "Amount evidence must be a monetary expression, not unrelated prose or numbers"
        )
    actual = (
        Decimal(str(payment.minimum)) if payment.minimum is not None else None,
        Decimal(str(payment.maximum)) if payment.maximum is not None else None,
    )
    if p.shape == "range":
        expected = (values[0], values[1]) if len(values) == 2 else None
    elif len(values) != 1:
        expected = None
    elif p.shape == "maximum":
        expected = (None, values[0])
    else:
        expected = (values[0], None)
    if actual != expected:
        raise ValueError(
            "Payment values must equal the normalized cited numbers and confirmed multipliers"
        )
