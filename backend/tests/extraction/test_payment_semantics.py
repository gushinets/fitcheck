"""B: prepared gold protocol. C: scorer wiring and retained semantic references.
These tests do NOT measure a live model's language understanding.
"""

import asyncio, json
from uuid import uuid4
import pytest
from llm_fakes import components
from payment_evaluation import cases, score, public_payment, history_sources, ROOT
from payment_proofs import proof_payment
from fitcheck_backend.extraction.ai import TextExtractor, extraction_policy
from fitcheck_backend.extraction.payment import Payment, validate_payment
from fitcheck_backend.llm.types import ProviderReply


@pytest.mark.parametrize("case", cases(), ids=lambda c: c["id"])
def test_prepared_gold_reply_roundtrips_contract_and_publication(case):
    gateway, _, ledger, adapter = components(
        [ProviderReply(json.dumps(case["prepared"]), 100, 40, None, None)],
        policy=extraction_policy(),
    )
    result = asyncio.run(
        TextExtractor(gateway, extraction_policy()).extract(uuid4(), case["source"])
    )
    assert score(case, result) and len(adapter.calls) == 1
    assert all(r["state"] == "succeeded" for r in ledger.rows.values())
    assert "proof" not in result


def test_coherent_semantic_error_is_an_evaluation_failure_not_a_backend_nlp_rule():
    case = next(c for c in cases() if c["id"] == "hourly-sales")
    bad = proof_payment(
        case["source"], "$500", ["500"], kind="hourly", period_quote="hourly sales"
    )
    payment = Payment.model_validate(bad)
    validate_payment(payment, case["source"])
    assert not score(case, public_payment(payment))


def test_all_historical_inputs_and_expectations_remain_available_to_evaluation():
    rows = json.loads(
        (ROOT / "test-fixtures/extraction-payment-history/cases.json").read_text(encoding="utf-8")
    )
    http = json.loads(
        (ROOT / "test-fixtures/extraction-payment-history/http-cases.json").read_text(encoding="utf-8")
    )
    assert len(rows) == 997 and len({r["id"] for r in rows}) == 997
    assert len(history_sources()) == 441 and len(http) == 88
    assert {r["historicalAccepted"] for r in rows} == {True, False}
    assert all(r["source"] and r["candidate"] for r in rows)


def test_live_eval_requires_separate_opt_in_and_explicit_selection(monkeypatch):
    import importlib.util

    path = ROOT / "backend/scripts/evaluate_extraction.py"
    spec = importlib.util.spec_from_file_location("extraction_eval", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.delenv("FITCHECK_RUN_LIVE_EVAL", raising=False)
    monkeypatch.delenv("FITCHECK_RUN_EXTRACTION_EVAL", raising=False)
    with pytest.raises(ValueError):
        module.require_live_permission(["dash-range"])
    monkeypatch.setenv("FITCHECK_RUN_LIVE_EVAL", "1")
    monkeypatch.setenv("FITCHECK_RUN_EXTRACTION_EVAL", "1")
    with pytest.raises(ValueError):
        module.require_live_permission([])
    module.require_live_permission(["dash-range"])


def test_legacy_references_have_identical_scoring_for_live_and_offline_results():
    from payment_evaluation import assess_public, http_sources

    reference = next(c for c in history_sources() if c["positives"])
    assert assess_public(reference, reference["positives"][0])["passed"] is True
    assert assess_public(reference, {"fixedBudget": 12345678})["passed"] is False
    negative = next(c for c in history_sources() if not c["positives"])
    assert assess_public(negative, {})["passed"] is None
    assert http_sources() and all(c["source"] for c in http_sources())


def test_shared_multiplier_scope_is_a_model_assignment_not_backend_language_inference():
    case = next(c for c in cases() if c["id"] == "shared-k")
    raw = json.loads(json.dumps(case["prepared"]["payment"]))
    raw["proof"]["numbers"][0]["multiplierIndex"] = None
    raw["minimum"] = 5
    payment = Payment.model_validate(raw)
    validate_payment(payment, case["source"])
    assert not score(case, public_payment(payment))


def test_amount_purpose_is_evaluated_semantically_not_by_a_client_spend_dictionary():
    case = next(c for c in cases() if c["id"] == "client-statistics")
    bad = proof_payment(
        case["source"], "$900", ["900"], minimum=900, context="Client spend: $900."
    )
    payment = Payment.model_validate(bad)
    validate_payment(payment, case["source"])
    assert not score(case, public_payment(payment))


def test_currency_ownership_is_a_semantic_evaluation_failure_even_for_literal_evidence():
    case = next(c for c in cases() if c["id"] == "client-currency-owner")
    bad = proof_payment(case["source"], "500", ["500"], currency_tokens=("USD",))
    payment = Payment.model_validate(bad)
    validate_payment(payment, case["source"])
    assert not score(case, public_payment(payment))


def test_detached_hyphen_meaning_is_not_a_formal_negative_sign_rule():
    # Retain the former "- USD 500" negative expectation on the semantic layer:
    # identical punctuation can be a list marker, so proof validity cannot grade it.
    source = "Build an API. Budget: - USD 500"
    payment = Payment.model_validate(
        proof_payment(source, "500", ["500"], currency_tokens=("USD",))
    )
    validate_payment(payment, source)
    assert not score(dict(expected={}), public_payment(payment))


def test_historical_http_scoring_prefers_payment_over_contract_rejection():
    from payment_evaluation import assess_public, http_sources

    rows = json.loads(
        (ROOT / "test-fixtures/extraction-payment-history/http-cases.json").read_text(encoding="utf-8")
    )
    references = {case["source"]: case for case in http_sources()}
    absent = [row for row in rows if row["expected"] == {}]
    assert len(absent) == 38
    assert len(rows) == 88 and len(references) == 36
    payable_sources = {row["source"] for row in rows if row["expected"]}
    mixed_sources = payable_sources & {row["source"] for row in absent}
    assert len(mixed_sources) == 8
    for row in rows:
        reference = references[row["source"]]
        expected_success = bool(row["expected"]) or row["source"] not in payable_sources
        assert assess_public(reference, row["expected"])["passed"] is expected_success
    for reference in references.values():
        assert assess_public(reference, {"fixedBudget": 12345678})["passed"] is False


@pytest.mark.parametrize(
    "source,expected",
    [
        (
            "Build a production API. Budget: USD 500k",
            {"fixedBudget": 500000, "budgetCurrency": "USD"},
        ),
        ("Build a production API. Budget: C$500", {}),
    ],
)
def test_historical_http_payment_and_absence_have_exclusive_success(source, expected):
    from payment_evaluation import assess_public, http_sources

    reference = next(case for case in http_sources() if case["source"] == source)
    assert reference["positives"] == [expected]
    assert assess_public(reference, expected)["passed"] is True
    assert assess_public(reference, {})["passed"] is (not expected)


def test_historical_http_reference_selection_is_independent_of_row_order(
    monkeypatch, tmp_path
):
    import payment_evaluation

    original = payment_evaluation.http_sources()
    rows = json.loads(
        (ROOT / "test-fixtures/extraction-payment-history/http-cases.json").read_text(encoding="utf-8")
    )
    path = tmp_path / "test-fixtures/extraction-payment-history/http-cases.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(list(reversed(rows))), encoding="utf-8")
    monkeypatch.setattr(payment_evaluation, "ROOT", tmp_path)
    reference_map = lambda cases: {case["source"]: case["positives"] for case in cases}
    assert reference_map(payment_evaluation.http_sources()) == reference_map(original)


def test_ambiguous_line_hyphen_scope_is_evaluated_semantically():
    # The same layout can mean a wrapped range or a new list item. Formal
    # evidence permits either selection; only the semantic reference grades it.
    source = "Fixed budget range: $250\n- $750"
    cropped = Payment.model_validate(
        proof_payment(source, "$250", ["250"], minimum=250)
    )
    validate_payment(cropped, source)
    assert not score(
        dict(
            expected={
                "fixedBudget": 250,
                "fixedBudgetMax": 750,
                "budgetCurrency": "USD",
            }
        ),
        public_payment(cropped),
    )

    source = "Rate: $50 per hour\n- $1,000 previously spent by the client."
    combined = Payment.model_validate(
        proof_payment(
            source,
            "$50 per hour\n- $1,000",
            ["50", "1,000"],
            minimum=50,
            maximum=1000,
            kind="hourly",
            period_quote="per hour",
            currency_tokens=("$", "$"),
        )
    )
    validate_payment(combined, source)
    assert not score(
        dict(expected={"hourlyRateMin": 50, "budgetCurrency": "USD"}),
        public_payment(combined),
    )


def test_omitting_an_unrecognized_word_range_is_a_semantic_evaluation_failure():
    case = next(c for c in cases() if c["id"] == "between-and-range")
    # No backend keyword classifier infers a range from "between". A model
    # that omits its connector declaration is wrong even with valid arithmetic.
    cropped = Payment.model_validate(proof_payment(case["source"], "$500", ["500"]))
    validate_payment(cropped, case["source"])
    assert not score(case, public_payment(cropped))


def test_cross_line_currency_word_ownership_stays_a_semantic_decision():
    source = "Fixed budget: 500\nUSD support is required for the checkout."
    wrong = Payment.model_validate(
        proof_payment(source, "500", ["500"], currency_tokens=("USD",))
    )
    validate_payment(wrong, source)
    assert not score(dict(expected={"fixedBudget": 500}), public_payment(wrong))


def test_omitting_an_unsupported_currency_is_a_semantic_evaluation_failure():
    case = next(c for c in cases() if c["id"] == "unsupported-cad-suffix")
    wrong = Payment.model_validate(
        proof_payment(case["source"], "500", ["500"], currency=None, currency_tokens=())
    )
    validate_payment(wrong, case["source"])
    assert not score(case, public_payment(wrong))


def test_ambiguous_quantity_association_is_scored_semantically():
    case = next(c for c in cases() if c["id"] == "budget-before-delivery-quantity")
    # Use ordered bounds in source order: a coherent but wrong quantity/range
    # association still belongs to semantic evaluation, not a days dictionary.
    source = case["source"].replace("14", "1400")
    bad = proof_payment(
        source, "€500 — 1400", ["500", "1400"], minimum=500,
        maximum=1400, currency="EUR", currency_tokens=("€",),
    )
    payment = Payment.model_validate(bad)
    validate_payment(payment, source)
    assert not score(case, public_payment(payment))


def test_false_non_currency_role_is_a_semantic_model_error():
    source = 'Fixed budget: $500–800 CAD, negotiable.'
    wrong = proof_payment(source, '$500–800', ['500', '800'], maximum=800)
    wrong['proof']['nonCurrencyCodes'] = [dict(text='CAD', occurrence=0)]
    payment = Payment.model_validate(wrong)
    validate_payment(payment, source)
    assert not score(dict(expected={}), public_payment(payment))
