"""Confirmed review regressions after the frozen A/B/C gate; no format search."""

import asyncio
import json
from uuid import uuid4

import pytest
from llm_fakes import components
from payment_proofs import proof_payment
from payment_stability_cases import review_regression_cases
from fitcheck_backend.extraction.ai import TextExtractor, extraction_policy
from fitcheck_backend.extraction.payment import Payment, validate_payment
from fitcheck_backend.llm.types import ProviderReply


def check(source, payment):
    validate_payment(Payment.model_validate(payment), source)


def test_unspaced_separator_does_not_extend_a_complete_range_into_a_quantity():
    source = "Fixed budget: €500–€800—2-week delivery required."
    check(
        source,
        proof_payment(
            source,
            "€500–€800",
            ["500", "800"],
            maximum=800,
            currency="EUR",
            currency_tokens=("€", "€"),
        ),
    )
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source, "€500", ["500"], currency="EUR", currency_tokens=("€",)
            ),
        )


def test_an_extra_currency_marked_amount_is_not_silently_discarded():
    source = "Fixed budget: €500–€800—€900 for the implementation."
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source,
                "€500–€800",
                ["500", "800"],
                maximum=800,
                currency="EUR",
                currency_tokens=("€", "€"),
            ),
        )


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_previous_paragraph_iso_word_does_not_qualify_bare_dollars(newline):
    source = (
        f"Required stack: PHP{newline}{newline}$500–$800 fixed budget for the project."
    )
    check(
        source,
        proof_payment(
            source, "$500–$800", ["500", "800"], maximum=800, currency_tokens=("$", "$")
        ),
    )


@pytest.mark.parametrize("prefix", ["CAD", "MXN", "PHP"])
def test_same_line_currency_qualifier_cannot_be_clipped_to_usd(prefix):
    source = f"Fixed budget: {prefix} $500."
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "$500", ["500"]))


@pytest.mark.parametrize("case", review_regression_cases(), ids=lambda c: c["id"])
def test_confirmed_review_inputs_publish_with_one_supplied_reply(case):
    source = case["source"]
    currency = case["expected"]["budgetCurrency"]
    payment = case["prepared"]["payment"]
    reply = ProviderReply(
        json.dumps(dict(title="Build API", skills=["Python"], payment=payment)),
        100,
        40,
        None,
        None,
    )
    policy = extraction_policy()
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), source))
    assert result.get("fixedBudget") == 500
    assert result.get("fixedBudgetMax") == case["expected"].get("fixedBudgetMax")
    assert result.get("budgetCurrency") == currency
    assert len(adapter.calls) == 1
    assert all(row["state"] == "succeeded" for row in ledger.rows.values())


def test_quantity_range_does_not_extend_a_complete_monetary_range():
    source = "Fixed budget: $500–$800 — 2–3 weeks to deliver the project."
    check(
        source,
        proof_payment(
            source, "$500–$800", ["500", "800"], maximum=800, currency_tokens=("$", "$")
        ),
    )
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "$500", ["500"]))


@pytest.mark.parametrize(
    "extra", ["2–3 EUR for implementation.", "2–€3 for implementation."]
)
def test_lookahead_cannot_silently_discard_an_explicit_monetary_range(extra):
    source = f"Fixed budget: €500–€800 — {extra}"
    with pytest.raises(ValueError):
        check(
            source,
            proof_payment(
                source,
                "€500–€800",
                ["500", "800"],
                maximum=800,
                currency="EUR",
                currency_tokens=("€", "€"),
            ),
        )


def test_unspaced_quantity_range_does_not_extend_a_single_fixed_budget():
    source = "Fixed budget: $500—2–3 weeks to deliver the project."
    check(source, proof_payment(source, "$500", ["500"]))


def test_quantity_range_does_not_extend_a_single_fixed_budget():
    source = "Fixed budget: $500 — 2–3 weeks to deliver the project."
    check(source, proof_payment(source, "$500", ["500"]))


@pytest.mark.parametrize(
    "expression,minimum,maximum,scales,markers",
    [
        ("$5–10k", 5000, 10000, [0, 0], ("$",)),
        ("$500 — $800", 500, 800, None, ("$", "$")),
        ("$500—800", 500, 800, None, ("$",)),
    ],
)
def test_single_amount_lookahead_preserves_mandatory_money_bounds(
    expression, minimum, maximum, scales, markers
):
    source = f"Fixed budget: {expression} for building a dashboard."
    numbers = ["5", "10"] if scales else ["500", "800"]
    check(
        source,
        proof_payment(
            source,
            expression,
            numbers,
            minimum=minimum,
            maximum=maximum,
            scales=scales,
            currency_tokens=markers,
        ),
    )
    first = numbers[0]
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "$" + first, [first], minimum=int(first)))


def test_compact_budget_before_separate_duration_cannot_be_cropped():
    source = "Fixed budget: $500–800 — 2 weeks to deliver the project."
    check(source, proof_payment(source, "$500–800", ["500", "800"], maximum=800))
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "$500", ["500"]))


def test_cropped_compact_budget_is_corrected_before_publication():
    source = "Fixed budget: $500–800 — 2 weeks to deliver the project."
    payments = [
        proof_payment(source, "$500", ["500"]),
        proof_payment(source, "$500–800", ["500", "800"], maximum=800),
    ]
    replies = [
        ProviderReply(
            json.dumps(dict(title="Build API", skills=["Python"], payment=payment)),
            100, 40, None, None,
        )
        for payment in payments
    ]
    policy = extraction_policy()
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), source))
    assert result.get("fixedBudget") == 500
    assert result.get("fixedBudgetMax") == 800
    assert result.get("budgetCurrency") == "USD"
    assert len(adapter.calls) == 2
    assert sorted(row["state"] for row in ledger.rows.values()) == ["failed", "succeeded"]


def test_canonical_word_range_cannot_be_cropped_before_prose():
    source = "Fixed budget: $500 to 800 for a complete redesign."
    check(source, proof_payment(source, "$500 to 800", ["500", "800"], maximum=800))
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "$500", ["500"]))


def test_unspaced_scalar_quantity_does_not_extend_a_single_budget():
    source = "Fixed budget: $500—2 weeks to deliver the project."
    check(source, proof_payment(source, "$500", ["500"]))


def test_cropped_word_range_is_corrected_before_publication():
    source = "Fixed budget: $500 to 800 for a complete redesign."
    payments = [
        proof_payment(source, "$500", ["500"]),
        proof_payment(source, "$500 to 800", ["500", "800"], maximum=800),
    ]
    replies = [
        ProviderReply(
            json.dumps(dict(title="Build API", skills=["Python"], payment=payment)),
            100, 40, None, None,
        )
        for payment in payments
    ]
    policy = extraction_policy()
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), source))
    assert result.get("fixedBudget") == 500
    assert result.get("fixedBudgetMax") == 800
    assert result.get("budgetCurrency") == "USD"
    assert len(adapter.calls) == 2
    assert sorted(row["state"] for row in ledger.rows.values()) == ["failed", "succeeded"]


@pytest.mark.parametrize("endpoint", ["$2", "2k"])
def test_scalar_quantity_exception_preserves_currency_and_scale_bounds(endpoint):
    source = f"Fixed budget: $500—{endpoint} weeks to deliver the project."
    with pytest.raises(ValueError):
        check(source, proof_payment(source, "$500", ["500"]))


def test_explicit_recipient_count_does_not_extend_a_canonical_money_range():
    from payment_final_cases import recipient_case
    case = recipient_case()
    check(case['source'], case['prepared']['payment'])


def test_recipient_proof_publishes_budget_with_one_reply():
    from payment_final_cases import recipient_case
    case = recipient_case()
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']),100,40,None,None)
    gateway, _, ledger, adapter = components([reply,reply],policy=policy)
    result = asyncio.run(TextExtractor(gateway,policy).extract(uuid4(),case['source']))
    assert result.get('fixedBudget')==500 and result.get('budgetCurrency')=='USD'
    assert 'fixedBudgetMax' not in result and 'hourlyRateMin' not in result
    assert len(adapter.calls)==1
    assert all(r['state']=='succeeded' for r in ledger.rows.values())


@pytest.mark.parametrize('case', __import__('payment_final_cases').scaled_recipient_cases(), ids=lambda c:c['id'])
def test_scaled_budget_retains_its_own_multiplier_before_an_independent_count(case):
    check(case['source'],case['prepared']['payment'])
    forged=json.loads(json.dumps(case['prepared']['payment']))
    forged['minimum']=5
    forged['proof']['numbers'][0]['multiplierIndex']=None
    with pytest.raises(ValueError):
        check(case['source'],forged)


@pytest.mark.parametrize('case', __import__('payment_final_cases').scaled_recipient_cases(), ids=lambda c:c['id'])
def test_scaled_recipient_budget_publishes_with_one_reply(case):
    policy=extraction_policy()
    reply=ProviderReply(json.dumps(case['prepared']),100,40,None,None)
    gateway,_,ledger,adapter=components([reply,reply],policy=policy)
    result=asyncio.run(TextExtractor(gateway,policy).extract(uuid4(),case['source']))
    assert result.get('fixedBudget')==5000 and result.get('budgetCurrency')=='USD'
    assert 'fixedBudgetMax' not in result and 'hourlyRateMin' not in result
    assert len(adapter.calls)==1
    assert all(r['state']=='succeeded' for r in ledger.rows.values())


@pytest.mark.parametrize('case',__import__('payment_final_cases').sentence_period_cases(),ids=lambda c:c['id'])
def test_sentence_period_is_optional_at_complete_unit_boundaries(case):
    check(case['source'],case['prepared']['payment'])


@pytest.mark.parametrize('case',__import__('payment_final_cases').sentence_period_cases(),ids=lambda c:c['id'])
def test_sentence_period_proofs_publish_with_one_reply(case):
    policy=extraction_policy()
    reply=ProviderReply(json.dumps(case['prepared']),100,40,None,None)
    gateway,_,ledger,adapter=components([reply,reply],policy=policy)
    result=asyncio.run(TextExtractor(gateway,policy).extract(uuid4(),case['source']))
    assert result.get('fixedBudget')==5000 and result.get('budgetCurrency')=='USD'
    assert 'fixedBudgetMax' not in result and 'hourlyRateMin' not in result
    assert len(adapter.calls)==1
    assert all(r['state']=='succeeded' for r in ledger.rows.values())


@pytest.mark.parametrize('expression',['$5','$5k'])
def test_sentence_period_does_not_allow_omitting_a_multiplier(expression):
    source='Audit the Python payments module. Fixed budget: $5k.'
    with pytest.raises(ValueError):
        check(source,proof_payment(source,expression,['5'],minimum=5))


def test_sentence_period_does_not_allow_a_clipped_unit_word():
    source='Audit the Python payments module. Fixed budget: $5 thousand.'
    with pytest.raises(ValueError):
        check(source,proof_payment(source,'$5 thousan',['5'],minimum=5))


def test_attached_multiplier_indices_cannot_be_swapped_between_bounds():
    from payment_final_cases import mixed_multiplier_case
    case=mixed_multiplier_case()
    payment=case['prepared']['payment']
    check(case['source'],payment)
    forged=json.loads(json.dumps(payment))
    forged['minimum']=10
    forged['maximum']=50000000
    forged['proof']['numbers'][0]['multiplierIndex']=1
    forged['proof']['numbers'][1]['multiplierIndex']=0
    with pytest.raises(ValueError):
        check(case['source'],forged)


def test_correct_mixed_multiplier_proof_publishes_with_one_reply():
    from payment_final_cases import mixed_multiplier_case
    case=mixed_multiplier_case()
    policy=extraction_policy()
    reply=ProviderReply(json.dumps(case['prepared']),100,40,None,None)
    gateway,_,ledger,adapter=components([reply,reply],policy=policy)
    result=asyncio.run(TextExtractor(gateway,policy).extract(uuid4(),case['source']))
    assert result.get('fixedBudget')==10000 and result.get('fixedBudgetMax')==50000
    assert result.get('budgetCurrency')=='USD' and 'hourlyRateMin' not in result
    assert len(adapter.calls)==1
    assert all(r['state']=='succeeded' for r in ledger.rows.values())


def test_swapped_multipliers_require_correction_before_publication():
    from payment_final_cases import mixed_multiplier_case
    case=mixed_multiplier_case()
    correct=case['prepared']
    forged=json.loads(json.dumps(correct))
    forged['payment']['minimum']=10
    forged['payment']['maximum']=50000000
    forged['payment']['proof']['numbers'][0]['multiplierIndex']=1
    forged['payment']['proof']['numbers'][1]['multiplierIndex']=0
    policy=extraction_policy()
    replies=[ProviderReply(json.dumps(value),100,40,None,None) for value in (forged,correct)]
    gateway,_,ledger,adapter=components(replies,policy=policy)
    result=asyncio.run(TextExtractor(gateway,policy).extract(uuid4(),case['source']))
    assert result.get('fixedBudget')==10000 and result.get('fixedBudgetMax')==50000
    assert result.get('budgetCurrency')=='USD'
    assert len(adapter.calls)==2
    assert sorted(r['state'] for r in ledger.rows.values())==['failed','succeeded']


@pytest.mark.parametrize('case',__import__('payment_final_cases').decimal_and_scale_owner_cases(),ids=lambda c:c['id'])
def test_zero_fraction_and_owned_scale_formal_evidence(case):
    check(case['source'],case['prepared']['payment'])
    if case['group']=='zero-fraction':
        forged=json.loads(json.dumps(case['prepared']['payment']))
        forged['minimum']=5000000
        with pytest.raises(ValueError):
            check(case['source'],forged)


@pytest.mark.parametrize('case',__import__('payment_final_cases').decimal_and_scale_owner_cases(),ids=lambda c:c['id'])
def test_zero_fraction_and_owned_scale_publish_with_one_reply(case):
    policy=extraction_policy()
    reply=ProviderReply(json.dumps(case['prepared']),100,40,None,None)
    gateway,_,ledger,adapter=components([reply,reply],policy=policy)
    result=asyncio.run(TextExtractor(gateway,policy).extract(uuid4(),case['source']))
    for key,value in case['expected'].items():
        assert result.get(key)==value
    assert 'fixedBudgetMax' not in result and 'hourlyRateMin' not in result
    assert len(adapter.calls)==1
    assert all(r['state']=='succeeded' for r in ledger.rows.values())


@pytest.mark.parametrize('case',[c for c in __import__('payment_final_cases').decimal_and_scale_owner_cases() if c['group']=='zero-fraction'],ids=lambda c:c['id'])
def test_inflated_leading_zero_amount_is_corrected_before_publication(case):
    correct=case['prepared']
    forged=json.loads(json.dumps(correct))
    forged['payment']['minimum']=5000000
    policy=extraction_policy()
    replies=[ProviderReply(json.dumps(value),100,40,None,None) for value in (forged,correct)]
    gateway,_,ledger,adapter=components(replies,policy=policy)
    result=asyncio.run(TextExtractor(gateway,policy).extract(uuid4(),case['source']))
    assert result.get('fixedBudget')==5000 and result.get('budgetCurrency')=='USD'
    assert len(adapter.calls)==2
    assert sorted(r['state'] for r in ledger.rows.values())==['failed','succeeded']


@pytest.mark.parametrize('previous',['10k','10 k'])
def test_foreign_suffix_cannot_be_borrowed_as_a_prefix(previous):
    source=f'Audience: {previous}.\n500 USD fixed budget for a complete redesign.'
    with pytest.raises(ValueError):
        check(source,proof_payment(source,'k.\n500 USD',['500'],minimum=500000,
            scales=[0],currency_tokens=('USD',)))


@pytest.mark.parametrize('case', __import__('payment_final_cases').leading_separator_cases(), ids=lambda c: c['id'])
def test_leading_separator_fraction_preserves_complete_evidence(case):
    check(case['source'], case['prepared']['payment'])
    forged = json.loads(json.dumps(case['prepared']['payment']))
    forged['minimum'] = 5000000
    with pytest.raises(ValueError):
        check(case['source'], forged)
    for fragment, value in ((case['prepared']['payment']['proof']['numbers'][0]['token'][:3], 0), ('5', 5000000)):
        cropped = json.loads(json.dumps(case['prepared']['payment']))
        cropped['proof']['numbers'][0]['token'] = fragment
        cropped['minimum'] = value
        with pytest.raises(ValueError):
            check(case['source'], cropped)


@pytest.mark.parametrize('case', __import__('payment_final_cases').leading_separator_cases(), ids=lambda c: c['id'])
def test_leading_separator_fraction_publishes_with_one_reply(case):
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result.get('fixedBudget') == 5000 and result.get('budgetCurrency') == 'USD'
    assert 'fixedBudgetMax' not in result and 'hourlyRateMin' not in result
    assert len(adapter.calls) == 1
    assert all(row['state'] == 'succeeded' for row in ledger.rows.values())


@pytest.mark.parametrize('case', __import__('payment_final_cases').leading_separator_cases(), ids=lambda c: c['id'])
def test_inflated_leading_separator_amount_requires_correction(case):
    correct = case['prepared']
    forged = json.loads(json.dumps(correct))
    forged['payment']['minimum'] = 5000000
    policy = extraction_policy()
    replies = [ProviderReply(json.dumps(value), 100, 40, None, None) for value in (forged, correct)]
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result.get('fixedBudget') == 5000 and result.get('budgetCurrency') == 'USD'
    assert len(adapter.calls) == 2
    assert sorted(row['state'] for row in ledger.rows.values()) == ['failed', 'succeeded']



def test_currency_dot_preserves_three_place_fraction():
    from payment_final_cases import decimal_boundary_cases
    case = decimal_boundary_cases()[0]
    check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result.get('fixedBudget') == 5000 and result.get('budgetCurrency') == 'USD'
    assert len(adapter.calls) == 1
    assert all(row['state'] == 'succeeded' for row in ledger.rows.values())


def test_currency_dot_cannot_be_removed_from_numeric_evidence():
    from payment_final_cases import decimal_boundary_cases
    case = decimal_boundary_cases()[0]
    forged = proof_payment(case['source'], 'USD.005m', ['005'],
        minimum=5000000, currency_tokens=('USD',), scales=[0])
    with pytest.raises(ValueError):
        check(case['source'], forged)

    policy = extraction_policy()
    replies = [ProviderReply(json.dumps(value), 100, 40, None, None) for value in (
        {**case['prepared'], 'payment': forged}, case['prepared'])]
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result.get('fixedBudget') == 5000 and result.get('budgetCurrency') == 'USD'
    assert len(adapter.calls) == 2
    assert sorted(row['state'] for row in ledger.rows.values()) == ['failed', 'succeeded']


@pytest.mark.parametrize('case', __import__('payment_final_cases').decimal_boundary_cases()[1:], ids=lambda c: c['id'])
def test_four_place_fraction_range_is_rejected_without_truncation(case):
    with pytest.raises(ValueError, match='at most 3 fractional digits'):
        check(case['source'], case['prepared']['payment'])
    first = case['prepared']['payment']['proof']['numbers'][0]['token']
    cropped = proof_payment(case['source'], '$' + first + 'm', [first],
        minimum=500, scales=[0])
    with pytest.raises(ValueError):
        check(case['source'], cropped)
    forged = json.loads(json.dumps(case['prepared']['payment']))
    forged['proof']['numbers'][0]['token'] = first[:-1]
    with pytest.raises(ValueError):
        check(case['source'], forged)


@pytest.mark.parametrize('case', __import__('payment_final_cases').decimal_boundary_cases()[1:], ids=lambda c: c['id'])
def test_unsupported_precision_returns_editable_draft_without_payment(case):
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result['title'] == 'Implement project' and result['description'] == case['source']
    assert not {'fixedBudget', 'fixedBudgetMax', 'budgetCurrency', 'hourlyRateMin', 'hourlyRateMax'} & result.keys()
    assert len(adapter.calls) == 2
    assert all(row['state'] == 'failed' for row in ledger.rows.values())


@pytest.mark.parametrize('literal', [
    '0.0005', '.0005', '0,0005', ',0005', '1.0000', '.0050', '0.00005', '.' + '0' * 78 + '5',
])
def test_monetary_fraction_limit_rejects_all_extra_digits_including_zeros(literal):
    from fitcheck_backend.extraction.payment_amounts import normalized_number
    with pytest.raises(ValueError, match='at most 3 fractional digits'):
        normalized_number(literal)


@pytest.mark.parametrize(('literal', 'expected'), [
    ('.5', '0.5'), (',05', '0.05'), ('0.005', '0.005'), ('.005', '0.005'),
    ('1,234', '1234'), ('1.234.567', '1234567'), ('1 234.56', '1234.56'),
])
def test_monetary_fraction_limit_preserves_supported_precision_and_grouping(literal, expected):
    from decimal import Decimal
    from fitcheck_backend.extraction.payment_amounts import normalized_number
    assert normalized_number(literal) == Decimal(expected)


@pytest.mark.parametrize('case', [c for c in __import__('payment_final_cases').grouped_precision_cases() if c['width'] <= 3], ids=lambda c: c['id'])
def test_grouped_decimals_follow_the_same_supported_precision(case):
    check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    for key, expected in case['expected'].items():
        assert result.get(key) == expected
    assert len(adapter.calls) == 1
    assert all(row['state'] == 'succeeded' for row in ledger.rows.values())


@pytest.mark.parametrize('case', [c for c in __import__('payment_final_cases').grouped_precision_cases() if c['width'] == 4], ids=lambda c: c['id'])
def test_grouped_decimals_cannot_exceed_the_three_digit_limit(case):
    with pytest.raises(ValueError, match='at most 3 fractional digits'):
        check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result['description'] == case['source']
    assert not {'fixedBudget', 'fixedBudgetMax', 'budgetCurrency'} & result.keys()
    assert len(adapter.calls) == 2
    assert all(row['state'] == 'failed' for row in ledger.rows.values())


@pytest.mark.parametrize('case', __import__('payment_final_cases').dollar_suffix_currency_cases(), ids=lambda c: c['id'])
def test_terminal_dollar_currency_code_cannot_be_omitted_from_evidence(case):
    with pytest.raises(ValueError):
        check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result['description'] == case['source']
    assert not {'fixedBudget', 'fixedBudgetMax', 'budgetCurrency'} & result.keys()
    assert len(adapter.calls) == 2
    assert all(row['state'] == 'failed' for row in ledger.rows.values())


def test_incorrect_usd_suffix_proof_can_be_corrected_to_no_payment():
    from payment_final_cases import dollar_suffix_currency_cases
    case = dollar_suffix_currency_cases()[0]
    corrected = {**case['prepared'], 'payment': None}
    policy = extraction_policy()
    replies = [ProviderReply(json.dumps(value), 100, 40, None, None) for value in (
        case['prepared'], corrected)]
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert not {'fixedBudget', 'fixedBudgetMax', 'budgetCurrency'} & result.keys()
    assert len(adapter.calls) == 2
    assert sorted(row['state'] for row in ledger.rows.values()) == ['failed', 'succeeded']


@pytest.mark.parametrize('source', [
    'Fixed budget: $500–800 USD.',
    'Fixed budget: $500–800\nCAD support is required.',
    'Fixed budget: $500–800\nPHP',
    'Build a $500–800 PHP integration for the sales team.',
    'CAD\nFixed budget: $500–800',
])
def test_suffix_check_preserves_supported_and_unowned_currency_controls(source):
    payment = proof_payment(source, '$500–800', ['500', '800'], maximum=800)
    if source.endswith('USD.'):
        payment['proof']['currencies'].append(dict(text='USD', occurrence=0))
    check(source, payment)


@pytest.mark.parametrize('case', __import__('payment_final_cases').unscaled_fraction_cases(), ids=lambda c: c['id'])
def test_currency_alone_never_scales_or_rounds_a_fraction(case):
    check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result.get('fixedBudget') == 0.003
    assert result.get('budgetCurrency') == case['expected']['budgetCurrency']
    assert len(adapter.calls) == 1
    assert all(row['state'] == 'succeeded' for row in ledger.rows.values())


@pytest.mark.parametrize('case', __import__('payment_final_cases').unscaled_fraction_cases(), ids=lambda c: c['id'])
def test_invented_thousandfold_scale_is_corrected_before_publication(case):
    correct = case['prepared']
    forged = json.loads(json.dumps(correct))
    forged['payment']['minimum'] = 3
    with pytest.raises(ValueError):
        check(case['source'], forged['payment'])
    policy = extraction_policy()
    replies = [ProviderReply(json.dumps(value), 100, 40, None, None) for value in (forged, correct)]
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result.get('fixedBudget') == 0.003
    assert result.get('budgetCurrency') == case['expected']['budgetCurrency']
    assert len(adapter.calls) == 2
    assert sorted(row['state'] for row in ledger.rows.values()) == ['failed', 'succeeded']


def test_technology_code_citation_keeps_the_complete_dollar_budget():
    from payment_final_cases import non_currency_code_case
    case = non_currency_code_case()
    check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    for key, expected in case['expected'].items():
        assert result.get(key) == expected
    assert len(adapter.calls) == 1
    assert all(row['state'] == 'succeeded' for row in ledger.rows.values())


@pytest.mark.parametrize('quote', [
    dict(text='PH', occurrence=0),
    dict(text='PHP, React', occurrence=0),
    dict(text='PHP', occurrence=1),
    dict(text='React', occurrence=0),
])
def test_non_currency_code_cannot_use_clipped_fabricated_or_unrelated_evidence(quote):
    from payment_final_cases import non_currency_code_case
    case = non_currency_code_case()
    payment = case['prepared']['payment']
    payment['proof']['nonCurrencyCodes'] = [quote]
    with pytest.raises(ValueError):
        check(case['source'], payment)


@pytest.mark.parametrize('unit', ['USD', 'EUR', 'RUB'])
def test_non_currency_role_cannot_hide_a_supported_currency(unit):
    source = f'Build an API. Fixed budget: $500–800 {unit}, negotiable.'
    payment = proof_payment(source, '$500–800', ['500', '800'], maximum=800)
    if unit == 'USD':
        payment['proof']['currencies'].append(dict(text=unit, occurrence=0))
    payment['proof']['nonCurrencyCodes'] = [dict(text=unit, occurrence=0)]
    with pytest.raises(ValueError):
        check(source, payment)


@pytest.mark.parametrize('source', [
    'CAD $500–800 fixed budget for implementing the API.',
    'PHP requirement. Fixed budget: $500–800.',
    'Fixed budget: $500–800\nPHP',
])
def test_non_currency_role_cannot_ignore_prefixes_or_borrow_other_code_occurrences(source):
    code = 'CAD' if source.startswith('CAD') else 'PHP'
    payment = proof_payment(source, '$500–800', ['500', '800'], maximum=800)
    payment['proof']['nonCurrencyCodes'] = [dict(text=code, occurrence=0)]
    with pytest.raises(ValueError):
        check(source, payment)


@pytest.mark.parametrize(('expression', 'units'), [
    ('500–800 USD', ('USD',)),
    ('500–800$', ('$',)),
])
def test_non_currency_code_links_to_the_complete_monetary_expression(expression, units):
    source = f'Build a {expression} PHP, React integration for the sales team.'
    payment = proof_payment(source, expression, ['500', '800'], maximum=800, currency_tokens=units)
    payment['proof']['nonCurrencyCodes'] = [dict(text='PHP', occurrence=0)]
    check(source, payment)


@pytest.mark.parametrize('case', __import__('payment_final_cases').forged_cad_non_currency_cases(), ids=lambda c: c['id'])
def test_false_cad_role_cannot_publish_usd(case):
    with pytest.raises(ValueError):
        check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result['title'] == case['prepared']['title']
    assert result['description'] == case['source']
    assert not {'fixedBudget', 'fixedBudgetMax', 'budgetCurrency'} & result.keys()
    assert len(adapter.calls) == 2
    assert all(row['state'] == 'failed' for row in ledger.rows.values())


@pytest.mark.parametrize('case', __import__('payment_final_cases').forged_cad_non_currency_cases(), ids=lambda c: c['id'])
def test_false_cad_role_is_corrected_to_no_payment(case):
    corrected = {**case['prepared'], 'payment': None}
    policy = extraction_policy()
    replies = [ProviderReply(json.dumps(value), 100, 40, None, None) for value in (
        case['prepared'], corrected)]
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert not {'fixedBudget', 'fixedBudgetMax', 'budgetCurrency'} & result.keys()
    assert len(adapter.calls) == 2
    assert sorted(row['state'] for row in ledger.rows.values()) == ['failed', 'succeeded']


@pytest.mark.parametrize('code', ['CAD', 'AUD', 'NZD', 'HKD', 'SGD', 'BRL', 'MXN', 'ARS'])
def test_reserved_dollar_denomination_cannot_be_waived_by_the_model(code):
    source = f'Fixed budget: $500–800 {code}, negotiable.'
    payment = proof_payment(source, '$500–800', ['500', '800'], maximum=800)
    payment['proof']['nonCurrencyCodes'] = [dict(text=code, occurrence=0)]
    with pytest.raises(ValueError):
        check(source, payment)


@pytest.mark.parametrize('code', ['CAD', 'cad', 'Cad'])
def test_reserved_dollar_denomination_is_required_regardless_of_following_prose(code):
    source = f'Fixed budget: $500–800 {code} for implementation.'
    payment = proof_payment(source, '$500–800', ['500', '800'], maximum=800)
    with pytest.raises(ValueError):
        check(source, payment)


@pytest.mark.parametrize('case', __import__('payment_final_cases').parenthesized_cad_cases(), ids=lambda c: c['id'])
def test_parenthesized_cad_cannot_publish_usd(case):
    with pytest.raises(ValueError):
        check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result['title'] == case['prepared']['title']
    assert result['description'] == case['source']
    assert not {'fixedBudget', 'fixedBudgetMax', 'budgetCurrency'} & result.keys()
    assert len(adapter.calls) == 2
    assert all(row['state'] == 'failed' for row in ledger.rows.values())


@pytest.mark.parametrize('case', __import__('payment_final_cases').parenthesized_cad_cases(), ids=lambda c: c['id'])
def test_parenthesized_cad_retries_and_accepts_corrected_no_payment(case):
    corrected = {**case['prepared'], 'payment': None}
    policy = extraction_policy()
    replies = [ProviderReply(json.dumps(value), 100, 40, None, None) for value in (
        case['prepared'], corrected)]
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert not {'fixedBudget', 'fixedBudgetMax', 'budgetCurrency'} & result.keys()
    assert len(adapter.calls) == 2
    assert sorted(row['state'] for row in ledger.rows.values()) == ['failed', 'succeeded']


@pytest.mark.parametrize(('expression', 'numbers', 'maximum'), [
    ('$500', ['500'], None), ('$500–800', ['500', '800'], 800),
])
def test_parenthesized_supported_currency_keeps_a_complete_correct_proof(expression, numbers, maximum):
    source = 'Fixed budget: ' + expression + ' (USD)'
    payment = proof_payment(source, expression, numbers, maximum=maximum, currency_tokens=('$', 'USD'))
    check(source, payment)


def test_parenthesized_currency_cannot_be_borrowed_from_another_amount():
    source = 'Client spend: 900 (USD). Fixed budget: 500.'
    payment = proof_payment(source, '500', ['500'], currency_tokens=('USD',))
    with pytest.raises(ValueError):
        check(source, payment)


@pytest.mark.parametrize('case', [
    *__import__('payment_final_cases').parenthesized_cad_quantity_cases(),
    *__import__('payment_final_cases').reserved_prefix_case_variants(),
], ids=lambda c: c['id'])
def test_currency_ownership_and_reserved_prefix_cannot_publish_usd(case):
    with pytest.raises(ValueError):
        check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result['description'] == case['source']
    assert not {'fixedBudget', 'fixedBudgetMax', 'budgetCurrency'} & result.keys()
    assert len(adapter.calls) == 2
    assert all(row['state'] == 'failed' for row in ledger.rows.values())


@pytest.mark.parametrize('case', __import__('payment_final_cases').complete_parenthesized_usd_cases(), ids=lambda c: c['id'])
def test_complete_parenthesized_denomination_quote_publishes_in_one_call(case):
    check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    for key in ('fixedBudget', 'fixedBudgetMax', 'budgetCurrency'):
        assert result.get(key) == case['expected'].get(key)
    assert len(adapter.calls) == 1
    assert all(row['state'] == 'succeeded' for row in ledger.rows.values())


def test_parenthesized_currency_belongs_to_the_preceding_amount_before_another_number():
    source = 'Client spend: 900 (USD) 500 fixed budget for the project.'
    payment = proof_payment(source, '500', ['500'], currency_tokens=('USD',))
    with pytest.raises(ValueError):
        check(source, payment)


def test_parenthesized_currency_can_prefix_an_amount_when_no_previous_value_exists():
    source = 'Fixed budget: (USD) 500–800 for implementing the project.'
    check(source, proof_payment(source, '500–800', ['500', '800'], maximum=800, currency_tokens=('USD',)))


@pytest.mark.parametrize(('amount', 'source_expression'), [
    ('$500 (USD', '$500 (USD)'),
    ('$500 (USD) (memo)', '$500 (USD) (memo)'),
    ('$500 (USD memo)', '$500 (USD memo)'),
])
def test_currency_coverage_does_not_hide_unquoted_delimiters_or_prose(amount, source_expression):
    source = 'Fixed budget: ' + source_expression
    payment = proof_payment(source, amount, ['500'], currency_tokens=('$', 'USD'))
    with pytest.raises(ValueError):
        check(source, payment)


def test_complete_parenthesized_currency_keeps_the_exact_fraction():
    source = 'Fixed budget: $0.003 (USD)'
    payment = proof_payment(source, '$0.003 (USD)', ['0.003'], minimum=0.003,
        currency_tokens=('$', 'USD'))
    check(source, payment)
    payment['minimum'] = 3
    with pytest.raises(ValueError):
        check(source, payment)


@pytest.mark.parametrize('case', __import__('payment_final_cases').currency_suffix_before_quantity_cases(), ids=lambda c: c['id'])
def test_currency_suffix_before_quantity_rejects_omitted_denomination(case):
    with pytest.raises(ValueError):
        check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result['description'] == case['source']
    assert not {'fixedBudget', 'fixedBudgetMax', 'budgetCurrency'} & result.keys()
    assert len(adapter.calls) == 2
    assert all(row['state'] == 'failed' for row in ledger.rows.values())


@pytest.mark.parametrize(('bad', 'good'), list(zip(
    __import__('payment_final_cases').currency_suffix_before_quantity_cases(),
    __import__('payment_final_cases').currency_suffix_before_quantity_cases(corrected=True),
)), ids=lambda c: c['id'])
def test_currency_suffix_before_quantity_accepts_corrected_second_reply(bad, good):
    policy = extraction_policy()
    replies = [ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
        for case in (bad, good)]
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), bad['source']))
    for key in ('fixedBudget', 'fixedBudgetMax', 'budgetCurrency'):
        assert result.get(key) == good['expected'].get(key)
    assert result['description'] == bad['source']
    assert len(adapter.calls) == 2
    assert sorted(row['state'] for row in ledger.rows.values()) == ['failed', 'succeeded']


@pytest.mark.parametrize(('expression', 'unit'), [('$500', '$'), ('$ 500', '$'), ('USD500', 'USD'), ('USD 500', 'USD')])
def test_complete_currency_prefix_remains_valid_after_an_independent_number(expression, unit):
    source = 'Other count: 24 ' + expression + ' fixed budget for the project.'
    check(source, proof_payment(source, expression, ['500'], currency_tokens=(unit,)))


def test_compact_currency_prefix_can_be_cited_outside_the_selected_numeric_quote():
    source = 'Other count: 24 USD500 fixed budget for the project.'
    check(source, proof_payment(source, '500', ['500'], currency_tokens=('USD',)))


@pytest.mark.parametrize('unit', ['USD.', '(USD)', '(USD.)'])
def test_closed_currency_suffix_cannot_be_borrowed_as_a_following_prefix(unit):
    source = 'Client spend: 900 ' + unit + ' 500 fixed budget for the project.'
    payment = proof_payment(source, unit + ' 500', ['500'], currency_tokens=('USD',))
    with pytest.raises(ValueError):
        check(source, payment)


@pytest.mark.parametrize('case', __import__('payment_final_cases').same_line_currency_prefix_cases(), ids=lambda c: c['id'])
def test_currency_uses_its_own_line_before_a_previous_line_number(case):
    check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    for key in ('fixedBudget', 'fixedBudgetMax', 'budgetCurrency'):
        assert result.get(key) == case['expected'].get(key)
    assert result['description'] == case['source']
    assert len(adapter.calls) == 1
    assert all(row['state'] == 'succeeded' for row in ledger.rows.values())


@pytest.mark.parametrize('newline', ['\n', '\r\n', '\r'])
@pytest.mark.parametrize(('code', 'unit'), [('RUB', 'руб.'), ('USD', 'USD.'), ('EUR', 'EUR.')])
def test_explicit_currency_can_use_another_line_without_a_same_line_number(newline, code, unit):
    source = 'Fixed budget: 500–800' + newline + unit
    payment = proof_payment(source, '500–800', ['500', '800'], maximum=800,
        currency=code, currency_tokens=(unit,))
    check(source, payment)


@pytest.mark.parametrize('newline', ['\n', '\r\n', '\r'])
@pytest.mark.parametrize('unit', ['USD.', '(USD)', '(USD.)'])
def test_closed_same_line_currency_cannot_be_borrowed_by_the_next_line(newline, unit):
    source = 'Client spend: 900 ' + unit + newline + '500 fixed budget for the project.'
    payment = proof_payment(source, '500', ['500'], currency_tokens=('USD',))
    with pytest.raises(ValueError):
        check(source, payment)


@pytest.mark.parametrize('case', __import__('payment_final_cases').currency_ownership_matrix(), ids=lambda c: c['id'])
def test_currency_ownership_matrix_admits_exact_proof_in_one_call(case):
    check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    for key in ('fixedBudget', 'fixedBudgetMax', 'budgetCurrency'):
        assert result.get(key) == case['expected'].get(key)
    assert result['description'] == case['source']
    assert len(adapter.calls) == 1
    assert all(row['state'] == 'succeeded' for row in ledger.rows.values())


@pytest.mark.parametrize('case', __import__('payment_final_cases').currency_ownership_rejection_cases(), ids=lambda c: c['id'])
def test_currency_ownership_guards_reject_twice_and_preserve_unpaid_draft(case):
    with pytest.raises(ValueError):
        check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result['description'] == case['source']
    assert not {'fixedBudget', 'fixedBudgetMax', 'budgetCurrency'} & result.keys()
    assert len(adapter.calls) == 2
    assert all(row['state'] == 'failed' for row in ledger.rows.values())


@pytest.mark.parametrize('case', [c for c in __import__('payment_final_cases').currency_ownership_matrix()
    if '-suffix-' in c['id']], ids=lambda c: c['id'])
def test_cross_line_currency_does_not_ignore_a_count_without_valid_independent_evidence(case):
    from copy import deepcopy
    payment = deepcopy(case['prepared']['payment'])
    payment['proof']['independentQuantities'] = []
    with pytest.raises(ValueError):
        check(case['source'], payment)


@pytest.mark.parametrize('quote', ['800 EUR', '800k', '800', '800 units', '3 CAD', '3 USD', '3 thousand'])
def test_independent_declarations_cannot_hide_money_or_scale(quote):
    source = 'Fixed budget: 500–800 EUR. 3 CAD; 3 USD; 3 thousand; 800k; 800 units.'
    if quote == '800 units':
        source = 'Fixed budget: 500–800 units EUR. 3 milestones.'
    payment = proof_payment(source, '500–800', ['500', '800'], maximum=800,
        currency='EUR', currency_tokens=('EUR',))
    payment['proof']['independentQuantities'] = [dict(text=quote, occurrence=0)]
    with pytest.raises(ValueError):
        check(source, payment)


def test_independent_quantity_must_not_overlap_cited_period():
    source = 'Rate: 500–800 USD. 2 hours for the project.'
    payment = proof_payment(source, '500–800', ['500', '800'], maximum=800,
        kind='hourly', currency_tokens=('USD',), period_quote='hours')
    payment['proof']['independentQuantities'] = [dict(text='2 hours', occurrence=0)]
    with pytest.raises(ValueError):
        check(source, payment)


@pytest.mark.parametrize('case', [c for c in __import__('payment_final_cases').currency_ownership_matrix()
    if '-suffix-LF-True-True' in c['id']], ids=lambda c: c['id'])
def test_currency_ownership_accepts_second_reply_with_the_exact_supported_currency(case):
    from copy import deepcopy
    wrong = deepcopy(case['prepared'])
    wrong['payment']['currency'] = None
    wrong['payment']['proof']['currencies'] = []
    policy = extraction_policy()
    replies = [ProviderReply(json.dumps(prepared), 100, 40, None, None)
        for prepared in (wrong, case['prepared'])]
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    for key in ('fixedBudget', 'fixedBudgetMax', 'budgetCurrency'):
        assert result.get(key) == case['expected'].get(key)
    assert result['description'] == case['source']
    assert len(adapter.calls) == 2
    assert sorted(row['state'] for row in ledger.rows.values()) == ['failed', 'succeeded']


@pytest.mark.parametrize(('source', 'quoted_end', 'canonical_end'), [
    ('USD. 500', 3, 4), ('USD., 500', 3, 4), ('USD.. 500', 3, 4),
    ('USD.003', 3, 3), ('руб. 500', 3, 4),
])
def test_currency_literal_boundary_is_idempotent_and_does_not_absorb_other_punctuation(source, quoted_end, canonical_end):
    from fitcheck_backend.extraction.payment_amounts import SourceNumbers
    indexed = SourceNumbers(source)
    span = indexed.currency_unit_span(0, quoted_end)
    assert span == (0, canonical_end)
    assert indexed.currency_unit_span(*span) == span
    assert indexed.currency_attachment_span(0, quoted_end) == span


@pytest.mark.parametrize('case', __import__('payment_final_cases').compact_currency_donor_cases(), ids=lambda c: c['id'])
def test_compact_currency_binding_survives_independent_quantity_declarations(case):
    if case['expected']:
        check(case['source'], case['prepared']['payment'])
    else:
        with pytest.raises(ValueError):
            check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert {key: result[key] for key in ('fixedBudget', 'fixedBudgetMax', 'budgetCurrency')
        if key in result} == case['expected']
    assert result['description'] == case['source']
    assert len(adapter.calls) == case.get('expected_attempts', 1)
    expected_state = 'succeeded' if case['expected'] else 'failed'
    assert all(row['state'] == expected_state for row in ledger.rows.values())


@pytest.mark.parametrize('case', [c for c in __import__('payment_final_cases').compact_currency_donor_cases()
    if '-LF-True' in c['id']], ids=lambda c: c['id'])
def test_compact_currency_borrowing_is_corrected_on_the_second_reply(case):
    corrected = {**case['prepared'], 'payment': proof_payment(
        case['source'], '500', ['500'], currency=None, currency_tokens=())}
    policy = extraction_policy()
    replies = [ProviderReply(json.dumps(prepared), 100, 40, None, None)
        for prepared in (case['prepared'], corrected)]
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result['fixedBudget'] == 500
    assert 'budgetCurrency' not in result
    assert result['description'] == case['source']
    assert len(adapter.calls) == 2
    assert sorted(row['state'] for row in ledger.rows.values()) == ['failed', 'succeeded']


@pytest.mark.parametrize('case', [
    *__import__('payment_final_cases').parenthesized_currency_range_cases(),
    *__import__('payment_final_cases').parenthesized_currency_range_cases(cropped=True),
    *__import__('payment_final_cases').compact_currency_suffix_cases(),
], ids=lambda c: c['id'])
def test_currency_range_and_suffix_review_guards(case):
    if case['expected']:
        check(case['source'], case['prepared']['payment'])
    else:
        with pytest.raises(ValueError):
            check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert {key: result[key] for key in ('fixedBudget', 'fixedBudgetMax', 'budgetCurrency')
        if key in result} == case['expected']
    assert result['description'] == case['source']
    assert len(adapter.calls) == case['expected_attempts']
    assert all(row['state'] == ('succeeded' if case['expected'] else 'failed')
        for row in ledger.rows.values())


@pytest.mark.parametrize('case', [
    *__import__('payment_final_cases').parenthesized_currency_range_cases(cropped=True),
    *[c for c in __import__('payment_final_cases').compact_currency_suffix_cases()
      if '-spaces-full' in c['id']],
], ids=lambda c: c['id'])
def test_currency_range_and_suffix_accept_corrected_second_reply(case):
    from copy import deepcopy
    corrected = deepcopy(case['prepared'])
    payment = corrected['payment']
    if case['id'].startswith('parenthesized-range-'):
        unit = payment['proof']['currencies'][0]['text']
        connector = 'to' if '-to-' in case['id'] else '–'
        corrected['payment'] = proof_payment(case['source'], f'500 ({unit}) {connector} 800 ({unit})',
            ['500', '800'], maximum=800, currency=payment['currency'], currency_tokens=(unit, unit))
        expected = dict(fixedBudget=500, fixedBudgetMax=800, budgetCurrency=payment['currency'])
    else:
        corrected['payment'] = proof_payment(case['source'], '500', ['500'],
            currency=None, currency_tokens=())
        expected = dict(fixedBudget=500)
    policy = extraction_policy()
    replies = [ProviderReply(json.dumps(value), 100, 40, None, None)
        for value in (case['prepared'], corrected)]
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert {key: result[key] for key in ('fixedBudget', 'fixedBudgetMax', 'budgetCurrency')
        if key in result} == expected
    assert result['description'] == case['source']
    assert len(adapter.calls) == 2
    assert sorted(row['state'] for row in ledger.rows.values()) == ['failed', 'succeeded']


@pytest.mark.parametrize('case', [
    *__import__('payment_final_cases').qualified_dollar_range_cases(),
    *__import__('payment_final_cases').qualified_dollar_range_cases(cropped=True),
], ids=lambda c: c['id'])
def test_qualified_dollar_range_is_complete_in_validator_and_pipeline(case):
    if case['expected']:
        check(case['source'], case['prepared']['payment'])
    else:
        with pytest.raises(ValueError):
            check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert {key: result[key] for key in ('fixedBudget', 'fixedBudgetMax', 'budgetCurrency')
        if key in result} == case['expected']
    assert result['description'] == case['source']
    assert len(adapter.calls) == case['expected_attempts']
    assert all(row['state'] == ('succeeded' if case['expected'] else 'failed')
        for row in ledger.rows.values())


@pytest.mark.parametrize('case', [c for c in __import__('payment_final_cases').qualified_dollar_range_cases()
    if '-to-' in c['id']], ids=lambda c: c['id'])
def test_qualified_dollar_range_accepts_explicit_connector_and_corrected_second_reply(case):
    from copy import deepcopy
    correct = deepcopy(case['prepared'])
    correct['payment']['proof']['rangeConnector'] = dict(text='to', occurrence=0)
    check(case['source'], correct['payment'])
    wrong = deepcopy(correct)
    proof = wrong['payment']['proof']
    proof['amount']['text'] = proof['amount']['text'].split(' to ')[0]
    proof['numbers'] = proof['numbers'][:1]
    proof['currencies'] = proof['currencies'][:1]
    proof['shape'] = 'single'
    proof['rangeConnector'] = None
    wrong['payment']['maximum'] = None
    policy = extraction_policy()
    replies = [ProviderReply(json.dumps(value), 100, 40, None, None) for value in (wrong, correct)]
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result['fixedBudget'] == 500 and result['fixedBudgetMax'] == 800
    assert result['budgetCurrency'] == 'USD' and result['description'] == case['source']
    assert len(adapter.calls) == 2
    assert sorted(row['state'] for row in ledger.rows.values()) == ['failed', 'succeeded']


@pytest.mark.parametrize('newline', ['\n', '\r\n', '\r'])
@pytest.mark.parametrize('prefix', ['us', 'USD'])
def test_dollar_unit_index_does_not_inherit_a_qualifier_from_another_line(newline, prefix):
    source = prefix + newline + newline + '$500 to $800 fixed budget for implementing the project.'
    check(source, proof_payment(source, '$500 to $800', ['500', '800'], maximum=800,
        currency_tokens=('$', '$')))


@pytest.mark.parametrize('case', __import__('payment_final_cases').spaced_dollar_evidence_cases(), ids=lambda c: c['id'])
def test_spaced_dollar_evidence_follows_existing_qualifier_rules(case):
    if case['expected']:
        check(case['source'], case['prepared']['payment'])
    else:
        with pytest.raises(ValueError):
            check(case['source'], case['prepared']['payment'])
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']), 100, 40, None, None)
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert {key: result[key] for key in ('fixedBudget', 'fixedBudgetMax', 'budgetCurrency')
        if key in result} == case['expected']
    assert result['description'] == case['source']
    assert len(adapter.calls) == case['expected_attempts']
    assert all(row['state'] == ('succeeded' if case['expected'] else 'failed')
        for row in ledger.rows.values())


def test_spaced_bare_dollar_range_accepts_a_corrected_second_reply():
    from copy import deepcopy
    case = next(c for c in __import__('payment_final_cases').spaced_dollar_evidence_cases()
        if c['id'] == 'spaced-dollar-us-space-True-False')
    wrong = deepcopy(case['prepared'])
    wrong['payment']['maximum'] = 900
    policy = extraction_policy()
    replies = [ProviderReply(json.dumps(value), 100, 40, None, None)
        for value in (wrong, case['prepared'])]
    gateway, _, ledger, adapter = components(replies, policy=policy)
    result = asyncio.run(TextExtractor(gateway, policy).extract(uuid4(), case['source']))
    assert result['fixedBudget'] == 500 and result['fixedBudgetMax'] == 800
    assert result['budgetCurrency'] == 'USD' and result['description'] == case['source']
    assert len(adapter.calls) == 2
    assert sorted(row['state'] for row in ledger.rows.values()) == ['failed', 'succeeded']
