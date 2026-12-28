"""Frozen A/B/C acceptance matrix; supplied proofs, never an NLP extractor."""

from payment_proofs import proof_payment


def stability_cases():
    rows = []

    def add(
        case_id, source, expression, numbers, minimum, maximum, currencies, scales=None
    ):
        rows.append(
            dict(
                id=case_id,
                source=source,
                expected=dict(
                    fixedBudget=minimum,
                    fixedBudgetMax=maximum,
                    budgetCurrency="USD" if currencies == ("$",) else "EUR",
                ),
                prepared=dict(
                    title="Build API",
                    skills=["Python"],
                    payment=proof_payment(
                        source,
                        expression,
                        numbers,
                        minimum=minimum,
                        maximum=maximum,
                        currency="USD" if currencies == ("$",) else "EUR",
                        currency_tokens=currencies,
                        scales=scales,
                    ),
                ),
            )
        )

    add(
        "stability-a-k",
        "Fixed budget: $5–10k for building a dashboard.",
        "$5–10k",
        ["5", "10"],
        5000,
        10000,
        ("$",),
        [0, 0],
    )
    add(
        "stability-a-thousand",
        "Fixed budget: €50–80 thousand for building a dashboard.",
        "€50–80 thousand",
        ["50", "80"],
        50000,
        80000,
        ("€",),
        [0, 0],
    )
    add(
        "stability-b-inline",
        "Fixed budget: €500–€800 — 2 million impressions required.",
        "€500–€800",
        ["500", "800"],
        500,
        800,
        ("€", "€"),
    )
    for label, newline in (("lf", "\n"), ("crlf", "\r\n"), ("cr", "\r")):
        for position, quantity in (
            ("after", f"2 million{newline}impressions"),
            ("before", f"2{newline}million impressions"),
        ):
            add(
                f"stability-b-{position}-{label}",
                f"Fixed budget: €500–€800 — {quantity} required.",
                "€500–€800",
                ["500", "800"],
                500,
                800,
                ("€", "€"),
            )
        add(
            f"stability-c-{label}",
            f"Design a banner. Fixed budget: €50–80{newline}Million-view campaign expected.",
            "€50–80",
            ["50", "80"],
            50,
            80,
            ("€",),
        )
        add(
            f"stability-wrapped-scale-{label}",
            f"Fixed budget: €50–80{newline}million euros for the project.",
            f"€50–80{newline}million euros",
            ["50", "80"],
            50000000,
            80000000,
            ("€", "euros"),
            [0, 0],
        )
    return rows


def review_regression_cases():
    """Confirmed review inputs after fb19c79; the original 15-case gate is unchanged."""
    cases = [
        dict(
            id=case_id,
            source=source,
            expected=dict(
                fixedBudget=500,
                budgetCurrency=currency,
                **({} if maximum is None else dict(fixedBudgetMax=maximum)),
            ),
            prepared=dict(
                title="Build API",
                skills=["Python"],
                payment=proof_payment(
                    source,
                    f"{unit}500" + (f"–{unit}800" if maximum is not None else ""),
                    ["500", "800"] if maximum is not None else ["500"],
                    maximum=maximum,
                    currency=currency,
                    currency_tokens=(unit, unit) if maximum is not None else (unit,),
                ),
            ),
        )
        for case_id, source, currency, unit, maximum in [
            (
                "review-single-budget-unspaced-quantity-range",
                "Fixed budget: $500—2–3 weeks to deliver the project.",
                "USD",
                "$",
                None,
            ),
            (
                "review-single-budget-quantity-range",
                "Fixed budget: $500 — 2–3 weeks to deliver the project.",
                "USD",
                "$",
                None,
            ),
            (
                "review-quantity-range",
                "Fixed budget: $500–$800 — 2–3 weeks to deliver the project.",
                "USD",
                "$",
                800,
            ),
            (
                "review-unspaced-quantity",
                "Fixed budget: €500–€800—2-week delivery required.",
                "EUR",
                "€",
                800,
            ),
            (
                "review-paragraph-qualifier",
                "Required stack: PHP\n\n$500–$800 fixed budget for the project.",
                "USD",
                "$",
                800,
            ),
        ]
    ]
    source = "Fixed budget: $500–800 — 2 weeks to deliver the project."
    cases.append(
        dict(
            id="review-compact-budget-before-duration",
            source=source,
            expected=dict(fixedBudget=500, fixedBudgetMax=800, budgetCurrency="USD"),
            prepared=dict(
                title="Build API",
                skills=["Python"],
                payment=proof_payment(source, "$500–800", ["500", "800"], maximum=800),
            ),
        )
    )
    for case_id, source, expression, numbers, maximum in [
        (
            "review-canonical-word-range",
            "Fixed budget: $500 to 800 for a complete redesign.",
            "$500 to 800", ["500", "800"], 800,
        ),
        (
            "review-single-budget-unspaced-scalar",
            "Fixed budget: $500—2 weeks to deliver the project.",
            "$500", ["500"], None,
        ),
    ]:
        cases.append(dict(
            id=case_id, source=source,
            expected=dict(fixedBudget=500, budgetCurrency="USD",
                          **({} if maximum is None else dict(fixedBudgetMax=maximum))),
            prepared=dict(title="Build API", skills=["Python"], payment=proof_payment(
                source, expression, numbers, maximum=maximum,
            )),
        ))
    return cases
