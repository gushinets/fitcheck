import pytest
from fitcheck_backend.extraction.ai import Payment
from fitcheck_backend.extraction.payment import validate_payment


def payment(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='500'):
    return Payment(kind=kind, minimum=minimum, maximum=maximum, currency=currency, evidence=evidence)


@pytest.mark.parametrize('source,value', [
    ('Build an API. Бюджет от 50 000 до 80 000 ₽', payment(minimum=50000, maximum=80000, currency='RUB', evidence='50 000')),
    ('Build an API. Budget: $500 to $800', payment(maximum=800, evidence='$500')),
    ('Build an API. Budget: from $500 to $800', payment(maximum=800, evidence='$500')),
    ('Build an API. Budget: $500–$800', payment(maximum=800, evidence='$500')),
    ('Build a production API.\nHourly rate:\n$25–50', payment(kind='hourly', minimum=25, maximum=50, evidence='$25')),
    ('Build a production API.\nПочасовая ставка:\n25–50 USD', payment(kind='hourly', minimum=25, maximum=50, evidence='25')),
    ('Build a production API.\nHourly:\n$25–50', payment(kind='hourly', minimum=25, maximum=50, evidence='$25')),
    ('Build a dashboard that analyzes hourly sales trends for a budget of $500.', payment(evidence='$500')),
    ('Build a dashboard that analyzes hourly sales trends\nfor a budget of $500.', payment(evidence='$500')),
    ('Build an API.\nAverage bid:\n$900\nBudget:\n$500', payment(evidence='$500')),
    ('Build an API.\nClient spend:\n$900\nBudget:\n$500', payment(evidence='$500')),
    ('Build an API. Budget: US$500', payment(evidence='$500')),
    ('Build an API. Budget: $500', payment(evidence='$500')),
    ('Build an API. Budget: 500', payment(currency=None)),
])
def test_accepts_complete_payment_in_its_source_context(source, value):
    validate_payment(value, source)


@pytest.mark.parametrize('source,value', [
    ('Build an API. Бюджет от 50 000 до 80 000 ₽', payment(minimum=50000, currency='RUB', evidence='50 000')),
    ('Build an API. Budget: $500 to $800', payment(evidence='$500')),
    ('Build an API. Budget: $500 to $800', payment(minimum=800, evidence='$800')),
    ('Build an API. Budget: $500 to $800', payment(currency=None, evidence='500')),
    ('Build a production API.\nHourly rate:\n$25–50', payment(minimum=25, maximum=50, evidence='$25')),
    ('Build a production API.\nAverage bid:\n$25–50', payment(minimum=25, maximum=50, evidence='$25')),
    ('Build a production API.\nClient spend:\n$25–50', payment(minimum=25, maximum=50, evidence='$25')),
    ('Build a dashboard that analyzes hourly sales trends for a budget of $500.', payment(kind='hourly', evidence='$500')),
    ('Build a dashboard that analyzes hourly sales trends\nfor a budget of $500.', payment(kind='hourly', evidence='$500')),
    ('Build an API. Budget: C$500', payment(evidence='$500')),
    ('Build an API. Budget: AU$500', payment(evidence='$500')),
    ('Build an API. Budget: C$500', payment(currency=None)),
    ('Build an API. Budget: AU$500', payment(currency=None)),
    ('Build an API. Budget: CAD 500', payment(currency=None)),
    ('Build an API. Budget: CAD500', payment(currency=None)),
])
def test_rejects_truncated_ranges_wrong_period_and_unsupported_currency(source, value):
    with pytest.raises(ValueError):
        validate_payment(value, source)


@pytest.mark.parametrize('source', [
    'Build an API.\nHourly rate:\n\n$25–50',
    'Build an API.\nHourly\nrate:\n$25–50',
    'Build an API.\nBudget:\n$25–50\nper hour',
])
def test_wrapped_payment_metadata_stays_attached(source):
    validate_payment(payment(kind='hourly', minimum=25, maximum=50, evidence='$25'), source)
    with pytest.raises(ValueError):
        validate_payment(payment(minimum=25, maximum=50, evidence='$25'), source)


@pytest.mark.parametrize('source', [
    'Build an API.\nBudget:\n$500\nper month',
    'Build an API.\nБюджет:\n500 USD\nв месяц',
])
def test_unsupported_period_on_next_line_cannot_become_fixed_budget(source):
    with pytest.raises(ValueError):
        validate_payment(payment(), source)


def test_long_whitespace_has_bounded_cpu_cost_and_preserves_budget():
    import time
    source = 'Build a production API.' + ' ' * 18000 + 'Budget: $500'
    began = time.process_time()
    validate_payment(payment(evidence='$500'), source)
    # CPU time excludes runner descheduling. The token scan normally takes a
    # few milliseconds; the former optional-whitespace regex took about a second.
    assert time.process_time() - began < 0.25
