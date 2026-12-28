"""A: fixed formal/protocol regression gate for the requested A/B/C classes.

Semantic accuracy remains in the unchanged 69-case evaluation corpus.
"""

import asyncio
import json
from uuid import uuid4

import pytest
from llm_fakes import components
from payment_proofs import proof_payment
from payment_stability_cases import stability_cases
from fitcheck_backend.extraction.ai import TextExtractor, extraction_policy
from fitcheck_backend.extraction.payment import Payment, validate_payment
from fitcheck_backend.llm.types import ProviderReply


@pytest.mark.parametrize("case", stability_cases(), ids=lambda c: c["id"])
def test_formal_matrix_accepts_complete_proof(case):
    validate_payment(
        Payment.model_validate(case["prepared"]["payment"]), case["source"]
    )


@pytest.mark.parametrize("case", stability_cases(), ids=lambda c: c["id"])
def test_prepared_matrix_publishes_without_a_correction_or_fallback(case):
    reply = ProviderReply(json.dumps(case["prepared"]), 100, 40, None, None)
    policy = extraction_policy()
    gateway, _, ledger, adapter = components([reply, reply], policy=policy)
    result = asyncio.run(
        TextExtractor(gateway, policy).extract(uuid4(), case["source"])
    )
    assert all(result.get(key) == value for key, value in case["expected"].items())
    assert len(adapter.calls) == 1
    assert all(row["state"] == "succeeded" for row in ledger.rows.values())


@pytest.mark.parametrize(
    "case",
    [c for c in stability_cases() if c["id"].startswith("stability-a-")],
    ids=lambda c: c["id"],
)
def test_compact_range_cannot_be_cropped_to_one_amount(case):
    usd = case["expected"]["budgetCurrency"] == "USD"
    bad = proof_payment(
        case["source"],
        "$5" if usd else "€50",
        ["5" if usd else "50"],
        minimum=5 if usd else 50,
        currency="USD" if usd else "EUR",
        currency_tokens=("$",) if usd else ("€",),
    )
    with pytest.raises(ValueError):
        validate_payment(Payment.model_validate(bad), case["source"])


@pytest.mark.parametrize(
    "case",
    [c for c in stability_cases() if c["id"].startswith("stability-c-")],
    ids=lambda c: c["id"],
)
def test_compound_word_cannot_supply_a_clipped_multiplier_even_at_context_edge(case):
    context = case["source"].split("-view")[0]
    expression = context[context.index("€50") :]
    bad = proof_payment(
        case["source"],
        expression,
        ["50", "80"],
        minimum=50000000,
        maximum=80000000,
        currency="EUR",
        currency_tokens=("€",),
        scales=[0, 0],
        context=context,
    )
    with pytest.raises(ValueError):
        validate_payment(Payment.model_validate(bad), case["source"])


@pytest.mark.parametrize(
    "case",
    [c for c in stability_cases() if c["id"].startswith("stability-wrapped-")],
    ids=lambda c: c["id"],
)
def test_true_wrapped_multiplier_cannot_be_omitted(case):
    bad = proof_payment(
        case["source"],
        "€50–80",
        ["50", "80"],
        minimum=50,
        maximum=80,
        currency="EUR",
        currency_tokens=("€",),
    )
    with pytest.raises(ValueError):
        validate_payment(Payment.model_validate(bad), case["source"])
