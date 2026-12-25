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
        (ROOT / "test-fixtures/extraction-payment-history/cases.json").read_text()
    )
    http = json.loads(
        (ROOT / "test-fixtures/extraction-payment-history/http-cases.json").read_text()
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


def test_all_historical_http_expectations_including_absence_are_scored():
    from payment_evaluation import assess_public, http_sources

    rows = json.loads(
        (ROOT / "test-fixtures/extraction-payment-history/http-cases.json").read_text()
    )
    references = {case["source"]: case for case in http_sources()}
    absent = [row for row in rows if row["expected"] == {}]
    assert len(absent) == 38
    for row in rows:
        reference = references[row["source"]]
        assert row["expected"] in reference["positives"]
        assert assess_public(reference, row["expected"])["passed"] is True
    for row in absent:
        assert (
            assess_public(references[row["source"]], {"fixedBudget": 12345678})[
                "passed"
            ]
            is False
        )
