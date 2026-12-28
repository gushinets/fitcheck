"""Prepared provider proofs for contract tests, never a semantic extractor."""


def proof_payment(
    source,
    expression,
    tokens,
    *,
    minimum=500,
    maximum=None,
    currency="USD",
    kind="fixed",
    scales=None,
    currency_tokens=("$",),
    period_quote=None,
    shape=None,
    context=None,
    range_connector=None,
):
    occurrences = {}
    quotes = []
    for token in currency_tokens:
        quotes.append(dict(text=token, occurrence=occurrences.get(token, 0)))
        occurrences[token] = occurrences.get(token, 0) + 1
    return dict(
        kind=kind,
        minimum=minimum,
        maximum=maximum,
        currency=currency,
        proof=dict(
            context=dict(text=context or source, occurrence=0),
            amount=dict(text=expression, occurrence=0),
            numbers=[
                dict(token=token, multiplierIndex=scale)
                for token, scale in zip(tokens, scales or [None] * len(tokens))
            ],
            currencies=quotes,
            period=dict(
                unit="hour" if kind == "hourly" else "unspecified",
                quote=dict(text=period_quote, occurrence=0) if period_quote else None,
            ),
            shape=shape or ("range" if len(tokens) == 2 else "single"),
            rangeConnector=dict(text=range_connector, occurrence=0)
            if range_connector
            else None,
        ),
    )
