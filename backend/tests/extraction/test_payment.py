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


@pytest.mark.parametrize('lead', ['от ', 'from ', ''])
def test_hourly_label_applies_to_wrapped_range_with_qualifier(lead):
    source = f'Build an API.\nПочасовая ставка:\n{lead}2000 до 3000 ₽'
    validate_payment(payment(kind='hourly', minimum=2000, maximum=3000, currency='RUB', evidence='2000'), source)
    with pytest.raises(ValueError):
        validate_payment(payment(minimum=2000, maximum=3000, currency='RUB', evidence='2000'), source)


@pytest.mark.parametrize('label', ['Pay per month:', 'Payment per month:', 'Оплата в месяц:'])
@pytest.mark.parametrize('lead', ['', 'from '])
def test_wrapped_monthly_pay_cannot_become_fixed_budget(label, lead):
    with pytest.raises(ValueError):
        validate_payment(payment(), f'Build an API.\n{label}\n{lead}$500')


@pytest.mark.parametrize('code', ['USD', 'EUR', 'RUB'])
@pytest.mark.parametrize('amount_text,minimum,maximum', [('500', 500, None), ('500–800', 500, 800)])
def test_currency_code_before_sentence_period_is_preserved(code, amount_text, minimum, maximum):
    validate_payment(payment(minimum=minimum, maximum=maximum, currency=code), f'Build an API. Budget: {amount_text} {code}.')


@pytest.mark.parametrize('source', [
    'Build a dashboard with a $500 budget.',
    'A $500 budget for building a dashboard.',
    'Build a dashboard with a $500–$800 budget.',
    'Budget: $500\nAPI integration required.',
    'Budget: $500–$800\nAPI integration required.',
    'Build an API.\nBudget:\nfrom $500 to $800',
])
def test_prose_and_next_line_acronyms_are_not_currency_qualifiers(source):
    validate_payment(payment(maximum=800 if '800' in source else None, evidence='$500'), source)


@pytest.mark.parametrize('source,minimum,maximum,evidence', [
    ('Build an API. Budget: USD 500k', 500000, None, '500'),
    ('Build an API. Budget: $5k–$10k', 5000, 10000, '$5'),
    ('Build an API. Budget: $2.5k–$3.5k', 2500, 3500, '$2.5'),
    ('Build an API. Budget: $500K.', 500000, None, '$500'),
    ('Build an API. Budget: $1m', 1000000, None, '$1'),
    ('Build an API. Budget: USD 5 тыс.', 5000, None, '5'),
    ('Build an API. Budget: USD 1 млн', 1000000, None, '1'),
])
def test_amount_multiplier_is_preserved(source, minimum, maximum, evidence):
    validate_payment(payment(minimum=minimum, maximum=maximum, evidence=evidence), source)


@pytest.mark.parametrize('source,minimum,maximum,evidence', [
    ('Build an API. Budget: USD 500k', 500, None, '500'),
    ('Build an API. Budget: $5k–$10k', 5, None, '$5'),
    ('Build an API. Budget: $5k–$10k', 5, 10, '$5'),
    ('Build an API. Budget: $5k–$10k', 5000, None, '$5'),
    ('Build an API. Budget: $1m', 1, None, '$1'),
    ('Build an API. Budget: USD 5 тыс.', 5, None, '5'),
])
def test_amount_multiplier_cannot_be_dropped_or_break_a_range(source, minimum, maximum, evidence):
    with pytest.raises(ValueError):
        validate_payment(payment(minimum=minimum, maximum=maximum, evidence=evidence), source)


@pytest.mark.parametrize('currency', ['CAD', 'AUD'])
def test_spaced_explicit_dollar_currency_cannot_become_usd(currency):
    with pytest.raises(ValueError):
        validate_payment(payment(evidence='$500'), f'Build an API. Budget: {currency} $500')


@pytest.mark.parametrize('lead', ['', 'approximately ', 'about ', 'от ', 'around '])
@pytest.mark.parametrize('layout', ['{label} {lead}{value}', '{label}\n{lead}{value}', '{label}\n\n{lead}{value}'])
@pytest.mark.parametrize('label,kind', [('Budget:', 'fixed'), ('Hourly rate:', 'hourly')])
@pytest.mark.parametrize('value,minimum,maximum,currency', [
    ('$5–10k', 5000, 10000, 'USD'),
    ('50–80 тыс. ₽', 50000, 80000, 'RUB'),
    ('500–800\nUSD', 500, 800, 'USD'),
    ('500–800\nEUR.', 500, 800, 'EUR'),
    ('$5k–$10k', 5000, 10000, 'USD'),
    ('$500', 500, None, 'USD'),
])
def test_payment_formats_compose_across_context_and_layout(lead, layout, label, kind, value, minimum, maximum, currency):
    source = 'Build a production API.\n' + layout.format(label=label, lead=lead, value=value)
    quote = value.splitlines()[0]
    validate_payment(payment(kind=kind, minimum=minimum, maximum=maximum, currency=currency, evidence=quote), source)
    with pytest.raises(ValueError):
        validate_payment(payment(kind='fixed' if kind == 'hourly' else 'hourly', minimum=minimum, maximum=maximum,
            currency=currency, evidence=quote), source)
    with pytest.raises(ValueError):
        validate_payment(payment(kind=kind, minimum=minimum, maximum=maximum, currency=None, evidence=quote), source)


@pytest.mark.parametrize('code', ['AU', 'CA', 'NZ', 'CAD', 'AUD', 'NZD'])
@pytest.mark.parametrize('gap', ['', ' ', '\n'])
def test_foreign_dollar_prefix_is_preserved_in_all_layouts(code, gap):
    source = f'Build an API. Budget: {code}{gap}$500'
    for guessed in ['USD', None]:
        with pytest.raises(ValueError):
            validate_payment(payment(currency=guessed, evidence='$500'), source)


@pytest.mark.parametrize('word', ['API', 'SQL', 'CSV', 'CRM'])
@pytest.mark.parametrize('gap', [' ', '\n'])
def test_technical_acronyms_do_not_become_currency_codes(word, gap):
    validate_payment(payment(evidence='$500'), f'Build a $500{gap}{word} integration')


@pytest.mark.parametrize('lead', ['about ', 'approximately ', 'around ', 'примерно ', ''])
@pytest.mark.parametrize('label', ['Pay per month:', 'Hourly rate:', 'Average bid:', 'Client spend:'])
def test_fixed_budget_cannot_escape_a_wrapped_label_through_prose(lead, label):
    with pytest.raises(ValueError):
        validate_payment(payment(), f'Build an API.\n{label}\n{lead}$500')


@pytest.mark.parametrize('value,minimum,maximum', [
    ('50–80 тыс. ₽', 50, 80000),
    ('$5–10k', 5, 10000),
    ('$5–10k', 5000, None),
])
def test_shared_multiplier_cannot_change_or_truncate_a_range(value, minimum, maximum):
    with pytest.raises(ValueError):
        validate_payment(payment(minimum=minimum, maximum=maximum, currency='RUB' if '₽' in value else 'USD', evidence=value),
            'Build an API. Budget: ' + value)


@pytest.mark.parametrize('value,minimum,maximum,currency', [
    ('$500–1k', 500, 1000, 'USD'),
    ('USD\n500–800', 500, 800, 'USD'),
    ('$5–10k\nUSD', 5000, 10000, 'USD'),
    ('5–10k', 5000, 10000, None),
])
def test_range_units_are_normalized_before_validation(value, minimum, maximum, currency):
    validate_payment(payment(minimum=minimum, maximum=maximum, currency=currency, evidence=value), 'Build an API. Budget: ' + value)


@pytest.mark.parametrize('label', ['Pay per annum:', 'Pay /month:', 'Оплата за месяц:', 'Annual salary:'])
def test_unsupported_pay_periods_remain_excluded_through_wrapping(label):
    with pytest.raises(ValueError):
        validate_payment(payment(), f'Build an API.\n{label}\nabout $500')


@pytest.mark.parametrize('code', ['CAD', 'AUD', 'NZD', 'GBP', 'BGN'])
def test_unsupported_currency_on_its_own_line_cannot_be_omitted(code):
    for guessed in [None, 'USD']:
        with pytest.raises(ValueError):
            validate_payment(payment(maximum=800, currency=guessed), f'Build an API. Budget: 500–800\n{code}')


@pytest.mark.parametrize('previous', ['Hourly rate:', 'Average bid:', 'Client spend:', 'per hour'])
@pytest.mark.parametrize('current,kind', [('Fixed budget:', 'fixed'), ('Hourly rate:', 'hourly')])
def test_current_payment_label_overrides_a_previous_isolated_label(previous, current, kind):
    source = f'Build an API.\n{previous}\n{current} $500'
    validate_payment(payment(kind=kind, evidence='$500'), source)
    with pytest.raises(ValueError):
        validate_payment(payment(kind='hourly' if kind == 'fixed' else 'fixed', evidence='$500'), source)


@pytest.mark.parametrize('period', ['per hour', '/hr', 'в час', 'за час'])
@pytest.mark.parametrize('lead', ['', 'approximately ', 'about '])
@pytest.mark.parametrize('layout', ['{period}\n{lead}$25–50', '{period}\nUSD\n{lead}25–50'])
def test_period_before_amount_defines_hourly_pay(period, lead, layout):
    source = 'Build an API.\n' + layout.format(period=period, lead=lead)
    validate_payment(payment(kind='hourly', minimum=25, maximum=50, evidence='25'), source)
    with pytest.raises(ValueError):
        validate_payment(payment(minimum=25, maximum=50, evidence='25'), source)


@pytest.mark.parametrize('code', ['MXN', 'ARS', 'GBP', 'JPY', 'PHP', 'BRL', 'R'])
@pytest.mark.parametrize('gap', ['', ' ', '\n'])
def test_explicit_foreign_code_with_dollar_sign_cannot_become_usd(code, gap):
    for guessed in ['USD', None]:
        with pytest.raises(ValueError):
            validate_payment(payment(currency=guessed, evidence='$500'), f'Build an API. Budget: {code}{gap}$500')


@pytest.mark.parametrize('requirements', ['PHP experience is required.', 'PHP developer needed.', 'PHP and SQL integration.'])
def test_currency_named_technology_in_next_requirement_is_not_a_money_unit(requirements):
    validate_payment(payment(evidence='$500'), f'Budget: $500\n{requirements}')


@pytest.mark.parametrize('code', ['PHP', 'USD', 'EUR', 'RUB', 'CAD'])
def test_standalone_currency_line_remains_a_money_unit(code):
    source = f'Build an API. Budget: 500\n{code}'
    if code in {'USD', 'EUR', 'RUB'}:
        validate_payment(payment(currency=code), source)
    for guessed in ([None, 'USD'] if code not in {'USD', 'EUR', 'RUB'} else [None]):
        with pytest.raises(ValueError):
            validate_payment(payment(currency=guessed), source)


@pytest.mark.parametrize('label,kind', [('Fixed budget:', 'fixed'), ('Hourly rate:', 'hourly')])
@pytest.mark.parametrize('layout', ['USD\n{label}\nabout 500', '{label}\nUSD\nabout 500'])
def test_currency_and_payment_kind_have_independent_metadata_scope(label, kind, layout):
    source = 'Build an API.\n' + layout.format(label=label)
    validate_payment(payment(kind=kind), source)


@pytest.mark.parametrize('qualifier', ['RD', 'NT', 'MX', 'BZ'])
def test_unknown_compact_dollar_qualifier_is_not_a_bare_us_dollar(qualifier):
    with pytest.raises(ValueError):
        validate_payment(payment(evidence='$500'), f'Build an API. Budget: {qualifier}$500')


@pytest.mark.parametrize('unit,currency', [('USD per hour', 'USD'), ('₽ в час', 'RUB'), ('USD/hr', 'USD'),
    ('per hour EUR', 'EUR'), ('EUR /hr', 'EUR')])
@pytest.mark.parametrize('layout', ['Budget: 25–50\n{unit}', '{unit}\nBudget: 25–50', 'Hourly rate:\n{unit}\nabout 25–50'])
def test_currency_and_period_form_one_metadata_unit(unit, currency, layout):
    source = 'Build an API.\n' + layout.format(unit=unit)
    validate_payment(payment(kind='hourly', minimum=25, maximum=50, currency=currency, evidence='25'), source)
    for guessed in [None, currency]:
        with pytest.raises(ValueError):
            validate_payment(payment(minimum=25, maximum=50, currency=guessed, evidence='25'), source)


@pytest.mark.parametrize('owner', ['Client spend:', 'Average bid:', 'Hourly rate:', 'Fixed budget:'])
@pytest.mark.parametrize('unit', ['USD', 'USD per hour', 'USD/hr'])
@pytest.mark.parametrize('layout', ['{owner}\n{unit}\nFixed budget: 500', '{owner}\n{unit}\nFixed budget:\nabout 500',
    '{owner} $900\n{unit}\nFixed budget: 500', '{owner}\n$900\n{unit}\nFixed budget: 500'])
def test_currency_owned_by_previous_fact_cannot_leak_to_new_budget(owner, unit, layout):
    source = 'Build an API.\n' + layout.format(owner=owner, unit=unit)
    validate_payment(payment(currency=None), source)
    with pytest.raises(ValueError):
        validate_payment(payment(), source)


@pytest.mark.parametrize('requirements', ['integration for the sales team', 'backend for our shop', 'experience required',
    'and React integration', 'project for the sales team'])
def test_php_modifier_of_technical_prose_is_not_a_currency(requirements):
    validate_payment(payment(evidence='$500'), f'Build a $500 PHP {requirements}.')


@pytest.mark.parametrize('source', ['Budget: 500 PHP', 'Budget: $500 PHP', 'Budget: $500 PHP per hour',
    'Budget: $500 PHP for the project', 'Budget: PHP 500', 'Budget: 500\nPHP', 'Budget: 500\nPHP per hour',
    'Budget: $500 PHP\nBuild an API for the shop.', 'Budget: $500 PHP only', 'Budget: $500 PHP total',
    'Budget: $500 PHP payment'])
def test_real_philippine_peso_units_remain_unsupported(source):
    for guessed in [None, 'USD']:
        with pytest.raises(ValueError):
            validate_payment(payment(currency=guessed), 'Build an API.\n' + source)
