"""A: literal evidence, arithmetic and structural checks; no NLP assertions."""

import time

import pytest
from pydantic import ValidationError
from payment_proofs import proof_payment
from fitcheck_backend.extraction.payment import Payment, validate_payment


def check(source, value):
    validate_payment(Payment.model_validate(value), source)


@pytest.mark.parametrize(
    "expression,tokens,scales,minimum,maximum,currency,raw",
    [
        ("$500–$800", ["500", "800"], None, 500, 800, "USD", ("$", "$")),
        ("50–80 тыс. ₽", ["50", "80"], [0, 0], 50000, 80000, "RUB", ("₽",)),
        ("$5–10k", ["5", "10"], [0, 0], 5000, 10000, "USD", ("$",)),
        ("$500–1k", ["500", "1"], [None, 0], 500, 1000, "USD", ("$",)),
        ("$5k–$10k", ["5", "10"], [0, 1], 5000, 10000, "USD", ("$", "$")),
        ("1 000,50 EUR", ["1 000,50"], None, 1000.5, None, "EUR", ("EUR",)),
        ("USD 1,000.50", ["1,000.50"], None, 1000.5, None, "USD", ("USD",)),
        ("500", ["500"], None, 500, None, None, ()),
    ],
)
def test_formal_amounts_and_explicit_multiplier_links(
    expression, tokens, scales, minimum, maximum, currency, raw
):
    source = "Build a production API. Budget: " + expression
    check(
        source,
        proof_payment(
            source,
            expression,
            tokens,
            scales=scales,
            minimum=minimum,
            maximum=maximum,
            currency=currency,
            currency_tokens=raw,
        ),
    )


def valid():
    source = "Build a production API. Budget: $500–$800"
    return source, proof_payment(
        source,
        "$500–$800",
        ["500", "800"],
        minimum=500,
        maximum=800,
        currency_tokens=("$", "$"),
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.update(minimum=501),
        lambda p: p.update(currency="EUR"),
        lambda p: p.update(maximum=None),
        lambda p: p["proof"].update(numbers=[dict(token="500", multiplierIndex=None)]),
        lambda p: p["proof"]["context"].update(text="invented"),
        lambda p: p["proof"]["amount"].update(text="$500"),
        lambda p: p["proof"]["amount"].update(text="$800"),
        lambda p: p["proof"]["numbers"][0].update(token="50"),
        lambda p: p["proof"].update(currencies=[]),
        lambda p: p.update(kind="hourly"),
        lambda p: p.update(minimum=-1),
        lambda p: p.update(minimum="500"),
        lambda p: p["proof"].update(shape="single"),
        lambda p: p["proof"]["context"].update(occurrence=True),
    ],
)
def test_rejects_tampered_or_incomplete_joint_proofs(mutate):
    source, p = valid()
    mutate(p)
    with pytest.raises((ValueError, ValidationError)):
        check(source, p)


@pytest.mark.parametrize("raw", ["C$", "AU$", "MXN $", "ARS $", "R$", "CAD", "PHP"])
def test_unsupported_cited_currency_cannot_be_substituted(raw):
    expression = f"{raw}500"
    source = "Build an API. Budget: " + expression
    p = proof_payment(source, expression, ["500"], currency_tokens=(raw,))
    with pytest.raises(ValueError):
        check(source, p)


def test_bare_dollar_cannot_be_cherry_picked_from_a_qualified_unit():
    source = "Build an API. Budget: C$500"
    p = proof_payment(source, "$500", ["500"])
    with pytest.raises(ValueError):
        check(source, p)


def test_proof_cannot_borrow_currency_from_another_number():
    source = "Client spend: $900. Task budget: 500"
    p = proof_payment(source, "500", ["500"])
    with pytest.raises(ValueError):
        check(source, p)


def test_number_cannot_be_borrowed_from_outside_the_selected_expression():
    source, p = valid()
    p["proof"]["numbers"][0]["token"] = "800"
    with pytest.raises(ValueError):
        check(source, p)


@pytest.mark.parametrize(
    "source", ["Build an API. Budget: -500", "Build an API. Budget: 1500"]
)
def test_numeric_fragments_and_negative_sign_cannot_be_omitted(source):
    p = proof_payment(source, "500", ["500"], currency=None, currency_tokens=())
    with pytest.raises(ValueError):
        check(source, p)


def test_multiplier_must_be_accounted_for_and_arithmetically_correct():
    source = "Build an API. Budget: $500k"
    p = proof_payment(source, "$500k", ["500"])
    with pytest.raises(ValueError):
        check(source, p)
    p["proof"]["numbers"][0]["multiplierIndex"] = 0
    with pytest.raises(ValueError):
        check(source, p)
    p["minimum"] = 500000
    check(source, p)


@pytest.mark.parametrize(
    "prefix", ["$5 " * 6000, " " * 18000], ids=["many-numbers", "long-whitespace"]
)
def test_large_source_is_bounded_and_quotes_pin_a_specific_occurrence(prefix):
    source = prefix + "Budget: $500"
    p = proof_payment(source, "$500", ["500"], context="Budget: $500")
    began = time.process_time()
    check(source, p)
    assert time.process_time() - began < 1


def test_duplicate_amount_occurrence_is_explicitly_pinned():
    source = "Old: $500. New: $500"
    p = proof_payment(source, "$500", ["500"], context="New: $500")
    check(source, p)
    p["proof"]["amount"]["occurrence"] = 1
    with pytest.raises(ValueError):
        check(source, p)


@pytest.mark.parametrize(
    "source,expression",
    [("Build an API. Budget: v500", "500"), ("Build an API. Budget: 500items", "500")],
)
def test_alphanumeric_identifiers_are_not_complete_numeric_tokens(source, expression):
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source, expression, ["500"], currency=None, currency_tokens=()
            ),
        )


def test_currency_evidence_cannot_be_a_substring_of_another_word():
    source = "USDX system. Budget: 500"
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "500", ["500"], currency_tokens=("USD",)))


def test_period_quote_must_preserve_complete_words():
    source = "Build an API. Hourly budget: $500"
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(source, "$500", ["500"], kind="hourly", period_quote="Hour"),
        )


def test_formal_per_unit_range_preserves_both_endpoints_without_inferencing_a_period():
    source = "Build an API. Rate: $25/h–$50/h"
    p = proof_payment(
        source,
        "$25/h–$50/h",
        ["25", "50"],
        minimum=25,
        maximum=50,
        kind="hourly",
        period_quote="/h",
        currency_tokens=("$", "$"),
    )
    check(source, p)


def test_repeated_formal_units_cannot_hide_a_cropped_range():
    source = "Build an API. Rate: $25/h–$50/h"
    p = proof_payment(
        source, "$25", ["25"], minimum=25, kind="hourly", period_quote="/h"
    )
    with pytest.raises(ValueError):
        check(source, p)


def test_currency_with_a_direct_link_to_the_selected_amount_is_not_borrowed():
    source = "Build an API. Budget: 500\nUSD\n5 years experience required."
    check(source, proof_payment(source, "500", ["500"], currency_tokens=("USD",)))


def test_symbol_of_another_amount_outside_the_expression_is_not_forced_into_payment():
    source = "Fixed budget: 500\n$900 client spend."
    check(
        source, proof_payment(source, "500", ["500"], currency=None, currency_tokens=())
    )


def test_multiplier_cannot_be_a_fragment_of_an_alphanumeric_identifier():
    source = "Build an API. Budget: $5k10"
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "$5k", ["5"], minimum=5000, scales=[0]))


@pytest.mark.parametrize(
    "raw,currency", [("U SD", "USD"), ("E UR", "EUR"), ("R UB", "RUB")]
)
def test_currency_letters_cannot_be_assembled_into_a_different_designation(
    raw, currency
):
    source = f"Build an API. Currency text: {raw}. Budget: 500"
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source, "500", ["500"], currency=currency, currency_tokens=(raw,)
            ),
        )


@pytest.mark.parametrize(
    "expression,currency,unit",
    [
        ("-$500", "USD", "$"),
        ("−€500", "EUR", "€"),
        ("− US $500", "USD", "US $"),
    ],
)
def test_negative_sign_before_currency_cannot_be_omitted(expression, currency, unit):
    source = "Build an API. Budget: " + expression
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source, "500", ["500"], currency=currency, currency_tokens=(unit,)
            ),
        )


@pytest.mark.parametrize("other", ["900", "900k", "900 тыс.", "900 m"])
def test_currency_attached_to_scaled_independent_amount_cannot_be_borrowed(other):
    source = f"Client spend: {other} USD. Budget: 500 EUR"
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "500", ["500"], currency_tokens=("USD",)))


@pytest.mark.parametrize("raw", ["1,23.567", "1.23,567"])
def test_unparseable_formal_number_raises_controlled_validation_error(raw):
    source = "Build an API. Budget: $" + raw
    with pytest.raises(ValueError, match="Invalid monetary number format"):
        check(source, proof_payment(source, "$" + raw, [raw]))


@pytest.mark.parametrize("quote", [" ", "\n", "\t", "\u00a0"])
def test_whitespace_is_not_literal_period_evidence(quote):
    source = "Build an API." + quote + "Budget: $500"
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(source, "$500", ["500"], kind="hourly", period_quote=quote),
        )


def test_scaled_attachment_index_still_requires_an_omitted_multiplier():
    source = "Build an API. Budget: $500k"
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "$500", ["500"]))


def test_scaled_attachment_preserves_a_valid_currency_and_multiplier_proof():
    source = "Build an API. Budget: 500k USD"
    check(
        source,
        proof_payment(
            source,
            "500k",
            ["500"],
            minimum=500000,
            scales=[0],
            currency_tokens=("USD",),
        ),
    )


@pytest.mark.parametrize(
    "source",
    [
        "Budget:\n- $500 for implementation.\n- Delivery in May.",
        "Fixed budget - $500",
        "Fixed budget: $500",
        "Budget:\r\n  -\t$500 for implementation.",
    ],
)
def test_detached_hyphen_does_not_negate_model_selected_amount(source):
    check(source, proof_payment(source, "$500", ["500"]))


@pytest.mark.parametrize("expression", ["-$ 500", "-USD 500", "− $500", "− USD 500"])
def test_signed_literals_remain_rejected_with_spacing_inside_currency_prefix(
    expression,
):
    source = "Build an API. Budget: " + expression
    unit = "USD" if "USD" in expression else "$"
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "500", ["500"], currency_tokens=(unit,)))


@pytest.mark.parametrize(
    "source,context,period",
    [
        ("Оплата: 500 ₽ за часть.", "500 ₽ за час", "за час"),
        ("Предчас: 500 ₽.", "час: 500 ₽.", "час"),
    ],
)
def test_period_quote_cannot_use_context_edges_to_clip_original_words(
    source, context, period
):
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source,
                "500 ₽",
                ["500"],
                kind="hourly",
                currency="RUB",
                currency_tokens=("₽",),
                period_quote=period,
                context=context,
            ),
        )


def test_literal_period_boundary_is_checked_at_original_context_offset():
    source = "Оплата: 500 ₽ за час."
    check(
        source,
        proof_payment(
            source,
            "500 ₽",
            ["500"],
            kind="hourly",
            currency="RUB",
            currency_tokens=("₽",),
            period_quote="за час",
            context="500 ₽ за час",
        ),
    )


def test_cited_unit_text_cannot_hide_a_range_connector():
    source = "Build an API. Rate: $25 to $50"
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source, "$25", ["25"], minimum=25, kind="hourly", period_quote="to"
            ),
        )


def test_literal_period_units_do_not_need_a_backend_language_dictionary():
    source = "Build an API. Rate: $25 quoted unit – $50 quoted unit"
    check(
        source,
        proof_payment(
            source,
            "$25 quoted unit – $50 quoted unit",
            ["25", "50"],
            minimum=25,
            maximum=50,
            kind="hourly",
            period_quote="quoted unit",
            currency_tokens=("$", "$"),
        ),
    )


def test_unrelated_partial_word_match_does_not_invalidate_whole_period_evidence():
    source = "Build an API. Hourly trends. Rate: $25 Hour"
    check(
        source,
        proof_payment(
            source,
            "$25",
            ["25"],
            minimum=25,
            kind="hourly",
            period_quote="Hour",
            context="Rate: $25 Hour",
        ),
    )


@pytest.mark.parametrize("connector", [" - ", " -\n", "\n– "])
def test_inline_and_explicit_range_connectors_still_preserve_both_bounds(connector):
    source = "$25 per hour" + connector + "$50 per hour"
    check(
        source,
        proof_payment(
            source,
            source,
            ["25", "50"],
            minimum=25,
            maximum=50,
            kind="hourly",
            period_quote="per hour",
            currency_tokens=("$", "$"),
        ),
    )
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source,
                "$25 per hour",
                ["25"],
                minimum=25,
                kind="hourly",
                period_quote="per hour",
            ),
        )


def test_ambiguous_line_hyphen_accepts_explicit_joint_range_evidence():
    source = "Rate: $50 per hour\n- $1,000"
    check(
        source,
        proof_payment(
            source,
            "$50 per hour\n- $1,000",
            ["50", "1,000"],
            minimum=50,
            maximum=1000,
            kind="hourly",
            period_quote="per hour",
            currency_tokens=("$", "$"),
        ),
    )


@pytest.mark.parametrize(
    "source,expression,numbers,minimum,maximum",
    [
        ("$100 - $250\n- $750", "$250\n- $750", ["250", "750"], 250, 750),
        ("$250\n- $750 - $900", "$250\n- $750", ["250", "750"], 250, 750),
        ("$250\n- $500\n- $750", "$250\n- $500\n- $750", ["250", "750"], 250, 750),
        (
            "$250\nOther fact: - $750",
            "$250\nOther fact: - $750",
            ["250", "750"],
            250,
            750,
        ),
    ],
)
def test_ambiguous_line_break_cannot_hide_mandatory_bounds_or_unrelated_tokens(
    source, expression, numbers, minimum, maximum
):
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source,
                expression,
                numbers,
                minimum=minimum,
                maximum=maximum,
                currency_tokens=("$", "$"),
            ),
        )


@pytest.mark.parametrize(
    "mutation", ["single", "cropped", "missing", "outside", "wrong", "fragment"]
)
def test_declared_connector_cannot_be_forged_or_used_with_cropped_range(mutation):
    source = "Fixed budget between $500 and $800. Another word: android."
    p = proof_payment(
        source,
        "$500 and $800",
        ["500", "800"],
        minimum=500,
        maximum=800,
        currency_tokens=("$", "$"),
        range_connector="and",
    )
    if mutation == "single":
        p["proof"]["shape"] = "single"
    elif mutation == "cropped":
        p = proof_payment(source, "$500", ["500"], range_connector="and")
    elif mutation == "missing":
        p["proof"]["rangeConnector"]["text"] = "invented"
    elif mutation == "outside":
        p["proof"]["rangeConnector"]["occurrence"] = 1
    elif mutation == "wrong":
        p["proof"]["rangeConnector"]["text"] = "between"
    else:
        p["proof"]["rangeConnector"]["text"] = "an"
    with pytest.raises(ValueError):
        check(source, p)


@pytest.mark.parametrize("multiplier", ["тысяча", "тысячи", "тысяч"])
@pytest.mark.parametrize("currency", ["рубль", "рубля", "рублей"])
def test_full_unit_designations_are_literal_normalization(multiplier, currency):
    source = f"50–80 {multiplier} {currency}"
    check(
        source,
        proof_payment(
            source,
            source,
            ["50", "80"],
            minimum=50000,
            maximum=80000,
            scales=[0, 0],
            currency="RUB",
            currency_tokens=(currency,),
        ),
    )


@pytest.mark.parametrize("connector", ["and", "et", "↔"])
def test_cited_range_connector_is_literal_evidence_not_a_backend_word_list(connector):
    source = f"$500 {connector} $800"
    check(
        source,
        proof_payment(
            source,
            source,
            ["500", "800"],
            minimum=500,
            maximum=800,
            currency_tokens=("$", "$"),
            range_connector=connector,
        ),
    )


@pytest.mark.parametrize("unit", ["USD", "EUR", "RUB", "рублей"])
def test_directly_attached_supported_currency_cannot_be_omitted(unit):
    source = f"500 {unit}"
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(source, "500", ["500"], currency=None, currency_tokens=()),
        )


@pytest.mark.parametrize("connector", ["-", "up-to"])
def test_sign_validation_preserves_a_range_dash_and_hyphenated_word_connector(
    connector,
):
    source = f"$500 {connector} $800"
    check(
        source,
        proof_payment(
            source,
            source,
            ["500", "800"],
            minimum=500,
            maximum=800,
            currency_tokens=("$", "$"),
            range_connector=connector,
        ),
    )


def test_explicit_cross_line_currency_evidence_remains_valid():
    source = "Fixed budget: 500\nUSD"
    check(source, proof_payment(source, "500", ["500"], currency_tokens=("USD",)))


@pytest.mark.parametrize("symbol,currency", [("€", "EUR"), ("₽", "RUB"), ("$", "USD")])
def test_cross_line_currency_symbol_can_still_be_explicitly_cited(symbol, currency):
    source = f"Fixed budget: 500\n{symbol}"
    check(
        source,
        proof_payment(
            source, "500", ["500"], currency=currency, currency_tokens=(symbol,)
        ),
    )


@pytest.mark.parametrize("symbol", ["€", "₽", "£"])
def test_same_line_currency_symbol_is_still_required(symbol):
    source = f"$500 {symbol}"
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "$500", ["500"]))


@pytest.mark.parametrize(
    "source", ["−($800)", "-($800)", "−(fee $800)", "−(тыс. $800)", "−тыс. $800"]
)
def test_negative_literal_sign_is_checked_in_original_source_outside_context(source):
    with pytest.raises(ValueError):
        check(
            source, proof_payment(source, "$800", ["800"], minimum=800, context="$800")
        )


def test_unsigned_grouping_remains_valid():
    source = "($800)"
    check(source, proof_payment(source, "$800", ["800"], minimum=800))


def test_actual_binary_range_dash_before_grouping_is_not_a_unary_minus():
    source = "$500 - ($800)"
    check(
        source,
        proof_payment(
            source,
            "$500 - ($800",
            ["500", "800"],
            minimum=500,
            maximum=800,
            currency_tokens=("$", "$"),
            range_connector="- (",
        ),
    )


@pytest.mark.parametrize("dash", ["-", "–", "—"])
@pytest.mark.parametrize("suffix", ["days to deliver", "widgets included"])
def test_uncited_dimension_does_not_force_a_payment_range(dash, suffix):
    source = f"Fixed budget: €500 {dash} 14 {suffix}"
    check(source, proof_payment(source, "€500", ["500"], currency="EUR", currency_tokens=("€",)))


@pytest.mark.parametrize("suffix", ["USD", "k USD"])
def test_formal_right_hand_unit_still_requires_both_bounds(suffix):
    source = f"Budget: $500 — 800 {suffix}"
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "$500", ["500"]))


@pytest.mark.parametrize("suffix", ["2-week delivery.", "2-widget package."])
@pytest.mark.parametrize("dash", ["-", "–", "—"])
@pytest.mark.parametrize("hyphen", ["-", "\u2010", "\u2011"])
def test_compound_quantity_does_not_extend_a_selected_budget_range(suffix, dash, hyphen):
    source = f"Fixed budget: $500–$800 {dash} {suffix.replace('-', hyphen)}"
    check(
        source,
        proof_payment(source, "$500–$800", ["500", "800"], maximum=800,
                      currency_tokens=("$", "$")),
    )
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "$500", ["500"]))


@pytest.mark.parametrize(
    "expression,tokens,scales,maximum,currency_tokens",
    [
        ("5–10k$", ["5", "10"], [0, 0], 10000, ("$",)),
        ("5k$–10k$", ["5", "10"], [0, 1], 10000, ("$", "$")),
        ("5 k$–10 k$", ["5", "10"], [0, 1], 10000, ("$", "$")),
        ("5m$–10m$", ["5", "10"], [0, 1], 10000000, ("$", "$")),
    ],
)
def test_multiplier_before_dollar_is_not_a_currency_qualifier(
    expression, tokens, scales, maximum, currency_tokens
):
    check(
        expression,
        proof_payment(expression, expression, tokens,
                      minimum=maximum // 2, maximum=maximum,
                      scales=scales, currency_tokens=currency_tokens),
    )


@pytest.mark.parametrize("prefix", ["C", "R", "MXN", "ARS", "AU", "NZ", "CAD"])
def test_currency_qualifier_after_number_still_cannot_be_clipped(prefix):
    source = f"Budget: 500{prefix}$"
    with pytest.raises(ValueError):
        check(source, proof_payment(source, source.split(": ")[1], ["500"]))


def test_multiplier_before_dollar_still_requires_scale_proof_and_arithmetic():
    source = "Budget: 5k$"
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "5k$", ["5"], minimum=5))


@pytest.mark.parametrize("currency", ["$", "€", "USD "])
@pytest.mark.parametrize(
    "tail", ["total to redesign the site.", "including implementation."]
)
def test_explicit_currency_on_upper_bound_preserves_range_before_prose(currency, tail):
    unit = "EUR" if currency == "€" else "USD"
    marker = currency.strip()
    expression = f"{currency}500–{currency}800"
    source = f"Fixed budget: {expression} {tail}"
    check(
        source,
        proof_payment(
            source,
            expression,
            ["500", "800"],
            maximum=800,
            currency=unit,
            currency_tokens=(marker, marker),
        ),
    )
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source,
                f"{currency}500",
                ["500"],
                currency=unit,
                currency_tokens=(marker,),
            ),
        )


@pytest.mark.parametrize("raw", [".5", ",5", ".50", ",50"])
def test_leading_decimal_is_a_complete_number_and_cannot_be_cropped(raw):
    source = f"Fixed budget: ${raw}k for redesigning a set of icons."
    check(source, proof_payment(source, f"${raw}k", [raw], minimum=500, scales=[0]))
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source,
                raw[1:] + "k",
                [raw[1:]],
                minimum=int(raw[1:]) * 1000,
                scales=[0],
            ),
        )


@pytest.mark.parametrize(
    "expression,maximum,markers",
    [
        ("$500", None, ("$",)),
        ("$500–$800", 800, ("$", "$")),
    ],
)
@pytest.mark.parametrize("gap", ["", " ", "\u00a0"])
def test_percentage_term_does_not_extend_a_payment(expression, maximum, markers, gap):
    source = f"Build a production API. Fixed budget: {expression} — 50{gap}% upfront."
    tokens = ["500", "800"] if maximum else ["500"]
    check(
        source,
        proof_payment(
            source, expression, tokens, maximum=maximum, currency_tokens=markers
        ),
    )
    if maximum:
        with pytest.raises(ValueError):
            check(source, proof_payment(source, "$500", ["500"]))


@pytest.mark.parametrize("sign", ["-", "−"])
def test_leading_decimal_cannot_hide_a_negative_sign(sign):
    source = f"Budget: {sign}$.5k"
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "$.5k", [".5"], scales=[0]))


@pytest.mark.parametrize("gap", ["", " ", "\u00a0"])
@pytest.mark.parametrize("dash", ["-", "–", "—"])
@pytest.mark.parametrize("marker", ["№", "#"])
def test_number_sign_identifier_does_not_extend_budget_range(gap, dash, marker):
    source = f"Задача {marker}{gap}1 {dash} 500–800 ₽ за разработку сайта."
    check(
        source,
        proof_payment(
            source,
            "500–800 ₽",
            ["500", "800"],
            maximum=800,
            currency="RUB",
            currency_tokens=("₽",),
        ),
    )
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(source, "500", ["500"], currency=None, currency_tokens=()),
        )
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source, "1", ["1"], minimum=1, currency=None, currency_tokens=()
            ),
        )


@pytest.mark.parametrize(
    "unit,currency",
    [
        ("евро", "EUR"),
        ("euro", "EUR"),
        ("euros", "EUR"),
        ("US dollar", "USD"),
        ("US dollars", "USD"),
        ("доллар США", "USD"),
        ("доллара США", "USD"),
        ("долларов США", "USD"),
    ],
)
def test_literal_currency_words_are_supported_and_mandatory(unit, currency):
    source = f"Build an API. Budget: 500–800 {unit}."
    check(
        source,
        proof_payment(
            source,
            f"500–800 {unit}",
            ["500", "800"],
            maximum=800,
            currency=currency,
            currency_tokens=(unit,),
        ),
    )
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source,
                "500–800",
                ["500", "800"],
                maximum=800,
                currency=None,
                currency_tokens=(),
            ),
        )


@pytest.mark.parametrize("unit", ["US dollars", "долларов США"])
@pytest.mark.parametrize("separator", [" ", "\n", "\r\n", "\r"])
def test_repeated_multiword_currency_preserves_both_bounds(unit, separator):
    unit = unit.replace(" ", separator)
    source = f"Budget: 500 {unit}–800 {unit}"
    check(
        source,
        proof_payment(
            source,
            source[8:],
            ["500", "800"],
            maximum=800,
            currency_tokens=(unit, unit),
        ),
    )
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(source, f"500 {unit}", ["500"], currency_tokens=(unit,)),
        )


@pytest.mark.parametrize("unit", ["US dollars", "долларов США"])
@pytest.mark.parametrize("separator", [" ", "\n", "\r\n"])
def test_multiword_currency_cannot_hide_a_negative_sign_or_be_borrowed(unit, separator):
    unit = unit.replace(" ", separator)
    source = f"Budget: -{unit} 500"
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(source, f"{unit} 500", ["500"], currency_tokens=(unit,)),
        )
    source = f"Client spend: 900k {unit}. Budget: 500 EUR"
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "500", ["500"], currency_tokens=(unit,)))


@pytest.mark.parametrize("unit", ["US dollars", "долларов США"])
@pytest.mark.parametrize("separator", [" ", "\n", "\r\n"])
def test_uncited_multiword_currency_on_next_line_does_not_change_ownership(unit, separator):
    unit = unit.replace(" ", separator)
    source = f"Fixed budget: 500\n{unit} payments are supported."
    check(
        source, proof_payment(source, "500", ["500"], currency=None, currency_tokens=())
    )


@pytest.mark.parametrize("prefix", ["# ", "## ", "######\t", "   # "])
@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_markdown_heading_does_not_turn_budget_into_identifier(prefix, newline):
    source = f"Fixed budget for the project:{newline}{prefix}500–800 EUR{newline}Build an API."
    check(
        source,
        proof_payment(
            source,
            "500–800 EUR",
            ["500", "800"],
            maximum=800,
            currency="EUR",
            currency_tokens=("EUR",),
        ),
    )
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(source, "500", ["500"], currency=None, currency_tokens=()),
        )


def test_attached_line_leading_hash_remains_an_identifier():
    source = "#1 - $500–$800 fixed budget for implementing the API."
    check(
        source,
        proof_payment(
            source, "$500–$800", ["500", "800"], maximum=800, currency_tokens=("$", "$")
        ),
    )
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source, "1", ["1"], minimum=1, currency=None, currency_tokens=()
            ),
        )


def test_markdown_budget_heading_at_source_start():
    source = "# 500–800 EUR\nBuild an API."
    check(
        source,
        proof_payment(
            source,
            "500–800 EUR",
            ["500", "800"],
            maximum=800,
            currency="EUR",
            currency_tokens=("EUR",),
        ),
    )


@pytest.mark.parametrize(
    "unit,factor",
    [
        ("thousand", 1000),
        ("million", 1000000),
        ("миллион", 1000000),
        ("миллиона", 1000000),
        ("миллионов", 1000000),
    ],
)
def test_spelled_out_multiplier_is_mandatory_and_arithmetically_linked(unit, factor):
    source = f"Fixed budget: 50–80 {unit} euros to build the dashboard."
    check(
        source,
        proof_payment(
            source,
            f"50–80 {unit} euros",
            ["50", "80"],
            minimum=50 * factor,
            maximum=80 * factor,
            scales=[0, 0],
            currency="EUR",
            currency_tokens=("euros",),
        ),
    )
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source,
                "50–80",
                ["50", "80"],
                minimum=50,
                maximum=80,
                currency="EUR",
                currency_tokens=("euros",),
            ),
        )


@pytest.mark.parametrize("unit", ["million", "thousand"])
@pytest.mark.parametrize("dimension", ["impressions", "widgets"])
@pytest.mark.parametrize(
    "expression,maximum,markers",
    [
        ("€500", None, ("€",)),
        ("€500–€800", 800, ("€", "€")),
    ],
)
def test_scaled_quantity_does_not_extend_selected_money(
    unit, dimension, expression, maximum, markers
):
    source = f"Ad campaign. Fixed budget: {expression} — 2 {unit} {dimension} required."
    check(
        source,
        proof_payment(
            source,
            expression,
            ["500", "800"] if maximum else ["500"],
            maximum=maximum,
            currency="EUR",
            currency_tokens=markers,
        ),
    )
    if maximum:
        with pytest.raises(ValueError):
            check(
                source,
                proof_payment(
                    source, "€500", ["500"], currency="EUR", currency_tokens=("€",)
                ),
            )


@pytest.mark.parametrize("unit,factor", [("million", 1000000), ("thousand", 1000)])
@pytest.mark.parametrize("notation", ["prefix", "suffix", "bare"])
def test_scaled_monetary_range_still_requires_complete_bounds(unit, factor, notation):
    expression = {
        "prefix": f"€5–€8 {unit}",
        "suffix": f"5–8 {unit} euros",
        "bare": f"€5–8 {unit}",
    }[notation]
    shared = notation != "prefix"
    source = expression + (
        " total for the implementation." if notation != "bare" else ""
    )
    markers = (
        ("€", "€")
        if notation == "prefix"
        else ("euros",)
        if notation == "suffix"
        else ("€",)
    )
    check(
        source,
        proof_payment(
            source,
            expression,
            ["5", "8"],
            minimum=5 * factor if shared else 5,
            maximum=8 * factor,
            scales=[0, 0] if shared else [None, 0],
            currency="EUR",
            currency_tokens=markers,
        ),
    )
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source,
                "€5" if notation != "suffix" else "5",
                ["5"],
                minimum=5,
                currency="EUR",
                currency_tokens=(markers[0],),
            ),
        )
