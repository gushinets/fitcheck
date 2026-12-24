"""Validate provider payment against normalized, complete source facts."""
from bisect import bisect_right
import re

from .payment_amounts import prices
from .payment_context import PaymentContexts


def validate_payment(payment, source):
    if payment is None:
        return
    evidence = list(re.finditer(re.escape(payment.evidence), source))
    if not evidence:
        raise ValueError('Payment evidence must be copied exactly from the task')
    evidence_ends = [match.end() for match in evidence]
    contexts = PaymentContexts(source)
    expected_currencies = {payment.currency} if payment.currency else set()
    for price in prices(source):
        witness = bisect_right(evidence_ends, price.start)
        if witness == len(evidence) or evidence[witness].start() >= price.end:
            continue
        (excluded, hourly, labelled), context_start, declared_currencies = contexts.rules(price.start, price.end)
        if excluded or (payment.kind == 'hourly') != hourly:
            continue
        currencies = price.currencies | declared_currencies
        if currencies != expected_currencies:
            continue
        if not currencies and not labelled:
            continue
        if price.maximum is not None:
            if (payment.minimum, payment.maximum) == (price.minimum, price.maximum):
                return
            continue
        before = source[max(context_start, price.start - 60):price.start]
        upper_only = bool(re.search(r'(?:\bup\s+to|до)\s*[^\d]*$', before, re.I))
        if upper_only:
            if payment.minimum is None and payment.maximum == price.minimum:
                return
        elif payment.minimum == price.minimum and payment.maximum in (None, price.minimum):
            return
    raise ValueError('Payment must preserve a complete source amount, currency and payment period; exclude client statistics')
