"""Semantic quality scorer for supplied/live outputs; never used by production."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KEYS = {
    "fixedBudget",
    "fixedBudgetMax",
    "hourlyRateMin",
    "hourlyRateMax",
    "budgetCurrency",
}


def cases():
    return json.loads(
        (ROOT / "test-fixtures/extraction-payment-semantics.json").read_text(encoding="utf-8")
    )


def money(value):
    return {key: value[key] for key in KEYS if key in value}


def score(case, value):
    return money(value) == case["expected"]


def assess_public(case, value):
    actual = money(value)
    if "expected" in case:
        return dict(id=case["id"], passed=score(case, value), payment=actual)
    return dict(
        id=case["id"],
        passed=actual in case["positives"] if case["positives"] else None,
        status="annotated-positive"
        if case["positives"]
        else "historical-negative-only-not-scored",
        payment=actual,
    )


def public_payment(payment):
    if payment is None:
        return {}
    result = {}
    for key, field in [
        ("minimum", "hourlyRateMin" if payment.kind == "hourly" else "fixedBudget"),
        ("maximum", "hourlyRateMax" if payment.kind == "hourly" else "fixedBudgetMax"),
    ]:
        if getattr(payment, key) is not None:
            result[field] = getattr(payment, key)
    if payment.currency:
        result["budgetCurrency"] = payment.currency
    return result


def history_sources():
    rows = json.loads(
        (ROOT / "test-fixtures/extraction-payment-history/cases.json").read_text(encoding="utf-8")
    )
    result = {}
    for row in rows:
        entry = result.setdefault(
            row["source"],
            dict(
                id=f"history-{len(result):04}",
                source=row["source"],
                positives=[],
                negatives=[],
            ),
        )
        target = entry["positives" if row["historicalAccepted"] else "negatives"]
        candidate = row["candidate"]
        value = {}
        if candidate:
            if candidate["minimum"] is not None:
                value[
                    "hourlyRateMin" if candidate["kind"] == "hourly" else "fixedBudget"
                ] = candidate["minimum"]
            if candidate["maximum"] is not None:
                value[
                    "hourlyRateMax"
                    if candidate["kind"] == "hourly"
                    else "fixedBudgetMax"
                ] = candidate["maximum"]
            if candidate["currency"]:
                value["budgetCurrency"] = candidate["currency"]
        if value not in target:
            target.append(value)
    return list(result.values())


def http_sources():
    rows = json.loads(
        (ROOT / "test-fixtures/extraction-payment-history/http-cases.json").read_text(encoding="utf-8")
    )
    result = {}
    for row in rows:
        entry = result.setdefault(
            row["source"],
            dict(
                id=f"http-history-{len(result):03}",
                source=row["source"],
                positives=[],
                negatives=[],
            ),
        )
        if row["expected"] not in entry["positives"]:
            entry["positives"].append(row["expected"])
    for entry in result.values():
        # Empty HTTP results may represent rejection of a deliberately invalid
        # provider reply. They are semantic references only without a known
        # payment expectation for the same source; keep raw variants untouched.
        payable = [value for value in entry["positives"] if value]
        entry["positives"] = payable or [{}]
    return list(result.values())
