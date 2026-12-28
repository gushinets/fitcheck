"""Frozen matrix from the final two-P2 stabilization request; supplied proofs only."""

from payment_proofs import proof_payment


def final_cases():
    rows = []
    for i, (amount, quantity, separator, suffix) in enumerate([
        (500, '100 words', '—', 'required'), (500, '500 words', '—', 'required'),
        (500, '1000 words', '—', 'required'), (500, '1000 words', ' — ', 'required'),
        (500, '2 weeks', '—', 'to deliver'), (500, '2–3 weeks', '—', 'to deliver'),
        (500, '50%', ' — ', 'upfront'), (20, '24 hours', '—', 'to deliver'),
        (20, '24 hours', ' — ', 'to deliver'),
        (500, '1000 widgets', '—', 'required'), (500, '1000 сущностей', '—', 'required'),
    ]):
        source = f'Write an article. Fixed budget: ${amount}{separator}{quantity} {suffix}.'
        payment = proof_payment(source, f'${amount}', [str(amount)], minimum=amount)
        payment['proof']['independentQuantities'] = [dict(text=quantity, occurrence=0)]
        rows.append(dict(id=f'final-quantity-{i}', group='quantity', source=source,
            expected=dict(fixedBudget=amount, budgetCurrency='USD'),
            prepared=dict(title='Write article', skills=[], payment=payment)))
    for i, (expression, numbers, minimum, maximum, currency, currencies, scales) in enumerate([
        ('$500–800', ['500','800'], 500,800,'USD',('$',),None),
        ('$500—800', ['500','800'], 500,800,'USD',('$',),None),
        ('$500–$800', ['500','800'], 500,800,'USD',('$','$'),None),
        ('$500 to 800', ['500','800'], 500,800,'USD',('$',),None),
        ('$5–10k', ['5','10'], 5000,10000,'USD',('$',),[0,0]),
        ('$500–1k', ['500','1'], 500,1000,'USD',('$',),[None,0]),
        ('€50–80 thousand', ['50','80'], 50000,80000,'EUR',('€',),[0,0]),
        ('50–80 тысяч рублей', ['50','80'], 50000,80000,'RUB',('рублей',),[0,0]),
        ('$500–800 — 2 weeks to deliver', ['500','800'], 500,800,'USD',('$',),None),
        ('€500–€800—2-week delivery required', ['500','800'], 500,800,'EUR',('€','€'),None),
    ]):
        source = f'Implement the project. Fixed budget: {expression}'
        monetary = expression.split(' — 2')[0].split('—2-week')[0]
        payment = proof_payment(source, monetary, numbers, minimum=minimum, maximum=maximum,
            currency=currency, currency_tokens=currencies, scales=scales)
        payment['proof']['independentQuantities'] = []
        rows.append(dict(id=f'final-money-{i}', group='money', source=source,
            expected=dict(fixedBudget=minimum, fixedBudgetMax=maximum, budgetCurrency=currency),
            prepared=dict(title='Implement project', skills=[], payment=payment)))
    rows.append(dict(id='final-no-budget', group='absent',
        source='Build an accessible React dashboard for retail analytics.', expected={},
        prepared=dict(title='Build dashboard', skills=['React'], payment=None)))
    for i, (source, expected) in enumerate([
        ('Average bid: $1,234,56\nBuild an accessible React dashboard for retail analytics.', {}),
        ('Build an accessible React dashboard. Average bid: $1,234,56\nRetail analytics required.', {}),
        ('Average bid: $1,234,56\nProposals: 24\nBuild an accessible React dashboard for retail analytics.', {'proposalCount':24}),
        ('Average bid: $1,234.56\nBuild an accessible React dashboard for retail analytics.', {'averageBid':1234.56,'averageBidCurrency':'USD'}),
    ]):
        rows.append(dict(id=f'final-statistics-{i}', group='statistics', source=source, expected=expected,
            prepared=dict(title='Build dashboard', skills=['React'], payment=None)))
    return rows


def recipient_case():
    """Confirmed post-gate review input; does not extend the frozen matrix."""
    source = 'Fixed budget: $500 to 2 reviewers for a joint audit.'
    payment = proof_payment(source, '$500', ['500'])
    payment['proof']['independentQuantities'] = [dict(text='2 reviewers', occurrence=0)]
    return dict(id='review-recipient-count', source=source,
        expected=dict(fixedBudget=500, budgetCurrency='USD'),
        prepared=dict(title='Joint audit', skills=[], payment=payment))


def scaled_recipient_cases():
    """Two literal scale spellings from the confirmed scaled-budget review."""
    rows = []
    for suffix in ('k', ' thousand'):
        expression = '$5' + suffix
        source = f'Fixed budget: {expression} to 2 reviewers for a joint audit.'
        payment = proof_payment(source, expression, ['5'], minimum=5000, scales=[0])
        payment['proof']['independentQuantities'] = [dict(text='2 reviewers', occurrence=0)]
        rows.append(dict(id='review-scaled-recipient-'+suffix.strip(), source=source,
            expected=dict(fixedBudget=5000, budgetCurrency='USD'),
            prepared=dict(title='Joint audit', skills=[], payment=payment)))
    return rows


def sentence_period_cases():
    """The two confirmed sentence-boundary sources, with/without quoted dot."""
    rows = []
    for quoted_dot in (False,True):
        dot='.' if quoted_dot else ''
        source='Audit the Python payments module. Fixed budget: $5k.'
        payment=proof_payment(source,'$5k'+dot,['5'],minimum=5000,scales=[0])
        payment['proof']['independentQuantities']=[]
        rows.append(dict(id=f'review-budget-period-{quoted_dot}',source=source,
            expected=dict(fixedBudget=5000,budgetCurrency='USD'),
            prepared=dict(title='Audit payments',skills=['Python'],payment=payment)))
        source='Fixed budget: $5k to 2 reviewers. Audit the Python payments module.'
        payment=proof_payment(source,'$5k',['5'],minimum=5000,scales=[0])
        payment['proof']['independentQuantities']=[dict(text='2 reviewers'+dot,occurrence=0)]
        rows.append(dict(id=f'review-quantity-period-{quoted_dot}',source=source,
            expected=dict(fixedBudget=5000,budgetCurrency='USD'),
            prepared=dict(title='Audit payments',skills=['Python'],payment=payment)))
    return rows


def mixed_multiplier_case():
    """Confirmed explicit multiplier-ownership finding; outside the fixed gate."""
    source='Fixed budget: $0.01m–$50k'
    payment=proof_payment(source,'$0.01m–$50k',['0.01','50'],minimum=10000,maximum=50000,
        scales=[0,1],currency_tokens=('$','$'))
    return dict(id='review-mixed-multiplier-ownership',source=source,
        expected=dict(fixedBudget=10000,fixedBudgetMax=50000,budgetCurrency='USD'),
        prepared=dict(title='Implement project',skills=[],payment=payment))


def decimal_and_scale_owner_cases():
    """Finite cases for the two confirmed numeric/attachment findings."""
    rows=[]
    for literal in ('0.005','0,005'):
        source=f'Fixed budget: ${literal}m.'
        payment=proof_payment(source,f'${literal}m',[literal],minimum=5000,scales=[0])
        rows.append(dict(id='review-zero-fraction-'+literal,group='zero-fraction',source=source,
            expected=dict(fixedBudget=5000,budgetCurrency='USD'),
            prepared=dict(title='Implement project',skills=[],payment=payment)))
    for name,newline in (('lf','\n'),('crlf','\r\n'),('cr','\r')):
        source=f'Audience: 10k.{newline}500 USD fixed budget for a complete redesign.'
        payment=proof_payment(source,'500 USD',['500'],minimum=500,currency_tokens=('USD',))
        rows.append(dict(id='review-foreign-scale-'+name,group='foreign-scale',source=source,
            expected=dict(fixedBudget=500,budgetCurrency='USD'),
            prepared=dict(title='Complete redesign',skills=[],payment=payment)))
        expression=f'$5{newline}k'
        source='Implement the project. Fixed budget: '+expression
        payment=proof_payment(source,expression,['5'],minimum=5000,scales=[0])
        rows.append(dict(id='review-wrapped-scale-'+name,group='wrapped-scale',source=source,
            expected=dict(fixedBudget=5000,budgetCurrency='USD'),
            prepared=dict(title='Implement project',skills=[],payment=payment)))
    return rows


def leading_separator_cases():
    """The two confirmed three-digit fractions without a leading zero."""
    rows = []
    for literal in ('.005', ',005'):
        source = f'Fixed budget: ${literal}m.'
        payment = proof_payment(source, f'${literal}m', [literal], minimum=5000, scales=[0])
        rows.append(dict(id='review-leading-separator-' + literal, source=source,
            expected=dict(fixedBudget=5000, budgetCurrency='USD'),
            prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def decimal_boundary_cases():
    """Three review inputs; four-place ranges intentionally exceed the fixed limit."""
    rows = []
    for name, expression, numbers, minimum, maximum, currencies, scales in (
        ('currency-dot', 'USD.005m', ['.005'], 5000, None, ('USD',), [0]),
        ('zero-range', '$0.0005m–$0.0008m', ['0.0005', '0.0008'], 500, 800, ('$', '$'), [0, 1]),
        ('separator-range', '$.0005m–$.0008m', ['.0005', '.0008'], 500, 800, ('$', '$'), [0, 1]),
    ):
        source = f'Fixed budget: {expression}.'
        payment = proof_payment(source, expression, numbers, minimum=minimum,
            maximum=maximum, currency_tokens=currencies, scales=scales)
        expected = dict(fixedBudget=minimum, budgetCurrency='USD') if name == 'currency-dot' else {}
        rows.append(dict(id='review-decimal-boundary-' + name, source=source,
            expected=expected, expected_attempts=1 if expected else 2,
            prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def grouped_precision_cases():
    """The same three-digit policy for both established grouping conventions."""
    rows = []
    for name, prefix, unit in (
        ('usd', '1,234.', '$'), ('eur', '1.234,', '€'),
    ):
        for width in (2, 3, 4):
            lower, upper = '0' * (width - 1) + '5', '0' * (width - 1) + '8'
            numbers = [prefix + lower, prefix + upper]
            expression = unit + numbers[0] + 'k–' + unit + numbers[1] + 'k'
            source = f'Fixed budget: {expression}.'
            # Values are exact for the supported widths; no floating-point arithmetic.
            minimum, maximum = ((1234050, 1234080) if width == 2 else
                (1234005, 1234008) if width == 3 else (1234000.5, 1234000.8))
            currency = 'USD' if name == 'usd' else 'EUR'
            payment = proof_payment(source, expression, numbers, minimum=minimum,
                maximum=maximum, currency=currency, currency_tokens=(unit, unit), scales=[0, 1])
            expected = dict(fixedBudget=minimum, fixedBudgetMax=maximum,
                budgetCurrency=currency) if width <= 3 else {}
            rows.append(dict(id=f'review-grouped-precision-{name}-{width}', width=width,
                source=source, expected=expected, expected_attempts=1 if expected else 2,
                prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def dollar_suffix_currency_cases():
    """Trailing denominations closed by a line or ordinary clause punctuation."""
    rows = []
    for suffix in ('CAD', 'CAD.', 'CAD, negotiable.', 'CAD; negotiable.', 'CAD. Negotiable.'):
        source = 'Fixed budget: $500–800 ' + suffix
        payment = proof_payment(source, '$500–800', ['500', '800'], maximum=800)
        rows.append(dict(id='review-dollar-suffix-' + suffix, source=source,
            expected={}, expected_attempts=2,
            prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def unscaled_fraction_cases():
    """The same 0.003 amount in each supported currency; no implicit scale."""
    rows = []
    for currency in ('USD', 'EUR', 'RUB'):
        for literal in ('0.003', '0,003'):
            expression = literal + ' ' + currency
            source = 'Build the payments dashboard. Fixed budget: ' + expression + '.'
            payment = proof_payment(source, expression, [literal], minimum=0.003,
                currency=currency, currency_tokens=(currency,))
            rows.append(dict(id=f'unscaled-fraction-{currency}-{literal}', source=source,
                expected=dict(fixedBudget=0.003, budgetCurrency=currency),
                prepared=dict(title='Fractional task', skills=['Python'], payment=payment)))
    return rows


def non_currency_code_case():
    """The review's technology list; PHP's role is an explicit model assertion."""
    source = 'Build a $500–800 PHP, React, and TypeScript integration for the sales team.'
    payment = proof_payment(source, '$500–800', ['500', '800'], maximum=800)
    payment['proof']['nonCurrencyCodes'] = [dict(text='PHP', occurrence=0)]
    return dict(id='review-non-currency-php-list', source=source,
        expected=dict(fixedBudget=500, fixedBudgetMax=800, budgetCurrency='USD'),
        prepared=dict(title='Build integration', skills=['PHP', 'React', 'TypeScript'], payment=payment))


def forged_cad_non_currency_cases():
    """The two confirmed CAD-to-USD bypasses through a false role declaration."""
    rows = []
    for suffix in ('CAD', 'CAD, negotiable.'):
        source = 'Fixed budget: $500–800 ' + suffix
        payment = proof_payment(source, '$500–800', ['500', '800'], maximum=800)
        payment['proof']['nonCurrencyCodes'] = [dict(text='CAD', occurrence=0)]
        rows.append(dict(id='review-forged-cad-role-' + suffix, source=source,
            expected={}, expected_attempts=2,
            prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def parenthesized_cad_cases():
    """The two reported currency-code enclosures, quoted incorrectly as USD."""
    rows = []
    for expression, numbers, maximum in (
        ('$500', ['500'], None), ('$500–800', ['500', '800'], 800),
    ):
        source = 'Fixed budget: ' + expression + ' (CAD)'
        payment = proof_payment(source, expression, numbers, maximum=maximum)
        rows.append(dict(id='review-parenthesized-cad-' + str(maximum), source=source,
            expected={}, expected_attempts=2,
            prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def parenthesized_cad_quantity_cases():
    """The denomination belongs to its preceding budget, not the next count."""
    rows = []
    for expression, numbers, maximum in (
        ('$500', ['500'], None), ('$500–800', ['500', '800'], 800),
    ):
        source = 'Fixed budget: ' + expression + ' (CAD) 3 milestones for the project.'
        payment = proof_payment(source, expression, numbers, maximum=maximum)
        rows.append(dict(id='review-cad-before-quantity-' + str(maximum), source=source,
            expected={}, expected_attempts=2,
            prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def reserved_prefix_case_variants():
    rows = []
    for prefix in ('CAD', 'cad', 'Cad'):
        source = f'Fixed budget: {prefix} $500–800. Build a website.'
        payment = proof_payment(source, '$500–800', ['500', '800'], maximum=800)
        rows.append(dict(id='review-reserved-prefix-' + prefix, source=source,
            expected={}, expected_attempts=2,
            prepared=dict(title='Build website', skills=[], payment=payment)))
    return rows


def complete_parenthesized_usd_cases():
    rows = []
    for expression, numbers, maximum in (
        ('$500', ['500'], None), ('$500–800', ['500', '800'], 800),
    ):
        expression += ' (USD)'
        source = 'Fixed budget: ' + expression
        payment = proof_payment(source, expression, numbers, maximum=maximum,
            currency_tokens=('$', 'USD'))
        expected = dict(fixedBudget=500, budgetCurrency='USD')
        if maximum is not None:
            expected['fixedBudgetMax'] = maximum
        rows.append(dict(id='review-full-parenthesized-usd-' + str(maximum), source=source,
            expected=expected,
            prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def currency_suffix_before_quantity_cases(*, corrected=False):
    """A following count cannot erase the preceding denomination."""
    rows = []
    for code, expression, suffix, quantity in (
        ('CAD', '$500–800', 'CAD', '3 milestones.'),
        ('EUR', '500–800', 'EUR', '3 milestones.'),
        ('RUB', '500–800', 'руб.', '2 этапа работ.'),
    ):
        for period in ('', '.'):
            source = expression + ' ' + suffix.rstrip('.') + period + ' ' + quantity
            payment = proof_payment(source, expression, ['500', '800'], maximum=800,
                currency='USD' if code == 'CAD' else None,
                currency_tokens=('$',) if code == 'CAD' else ())
            expected = {}
            if corrected:
                payment = None if code == 'CAD' else proof_payment(
                    source, expression, ['500', '800'], maximum=800,
                    currency=code, currency_tokens=(suffix.rstrip('.'),))
                if code != 'CAD':
                    expected = dict(fixedBudget=500, fixedBudgetMax=800, budgetCurrency=code)
            rows.append(dict(id=f'currency-before-count-{code}-{bool(period)}-{corrected}',
                source=source, expected=expected, expected_attempts=1 if corrected else 2,
                prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def same_line_currency_prefix_cases():
    """The currency's own line wins over an unrelated preceding-line count."""
    rows = []
    for code, unit in (('RUB', 'руб.'), ('USD', 'USD.'), ('EUR', 'EUR.')):
        for name, newline in (('LF', '\n'), ('CRLF', '\r\n'), ('CR', '\r')):
            source = 'Этапов: 3' + newline + unit + ' 500–800 — фиксированный бюджет проекта.'
            payment = proof_payment(source, '500–800', ['500', '800'], maximum=800,
                currency=code, currency_tokens=(unit,))
            rows.append(dict(id=f'same-line-currency-prefix-{code}-{name}', source=source,
                expected=dict(fixedBudget=500, fixedBudgetMax=800, budgetCurrency=code),
                prepared=dict(title='Разработать проект', skills=[], payment=payment)))
    return rows


def currency_ownership_matrix():
    """Fixed symmetric ownership gate: geometry varies, payment meaning does not."""
    rows = []
    for code, unit, quantity in (
        ('RUB', 'руб.', '2 этапа'), ('EUR', 'EUR.', '3 milestones'),
        ('USD', 'USD.', '3 milestones'),
    ):
        for order in ('prefix', 'suffix', 'inline'):
            layouts = (('inline', ' '),) if order == 'inline' else (
                ('LF', '\n'), ('CRLF', '\r\n'), ('CR', '\r'))
            for layout, newline in layouts:
                for quoted_dot in (True, False):
                    for full_amount in (True, False):
                        if order == 'prefix':
                            header = 'Этапов: 3' if code == 'RUB' else 'Deliverables: 3'
                            expression = unit + ' 500–800'
                            source = header + newline + expression + ' — fixed project budget.'
                        else:
                            expression = '500–800' + newline + unit
                            header = 'Фиксированный бюджет: ' if code == 'RUB' else 'Fixed budget: '
                            source = header + expression + ' ' + quantity + ' for the project.'
                        payment = proof_payment(source, expression if full_amount else '500–800',
                            ['500', '800'], maximum=800, currency=code,
                            currency_tokens=(unit if quoted_dot else unit.rstrip('.'),))
                        if order != 'prefix':
                            payment['proof']['independentQuantities'] = [dict(text=quantity, occurrence=0)]
                        rows.append(dict(id=f'currency-owner-{code}-{order}-{layout}-{quoted_dot}-{full_amount}',
                            source=source, expected=dict(fixedBudget=500, fixedBudgetMax=800, budgetCurrency=code),
                            prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def currency_ownership_rejection_cases():
    """Mandatory denominations, foreign owners and fabricated role declarations."""
    from copy import deepcopy
    rows = []

    def add(case_id, source, payment):
        rows.append(dict(id=case_id, source=source, expected={}, expected_attempts=2,
            prepared=dict(title='Implement project', skills=[], payment=payment)))

    for n, source in enumerate((
        '$500–800 CAD. 3 milestones.', '$500–800 CAD 3 milestones.',
        '$500 (CAD) 3 milestones.', '$500–800 (CAD) 3 milestones.',
        'cad $500–800', 'Cad $500–800', '$500–800 CAD, negotiable.',
    )):
        expression = '$500' if source.startswith('$500 (') else '$500–800'
        numbers = ['500'] if expression == '$500' else ['500', '800']
        payment = proof_payment(source, expression, numbers,
            maximum=None if len(numbers) == 1 else 800)
        add(f'owner-foreign-{n}', source, payment)
        if '3 milestones' in source:
            declared = deepcopy(payment)
            declared['proof']['independentQuantities'] = [dict(text='3 milestones', occurrence=0)]
            add(f'owner-foreign-with-quantity-{n}', source, declared)
        forged = deepcopy(payment)
        code = 'CAD' if 'CAD' in source else source[:3]
        forged['proof']['nonCurrencyCodes'] = [dict(text=code, occurrence=0)]
        add(f'owner-forged-non-currency-{n}', source, forged)
        forged = deepcopy(payment)
        end = source.find(' 3 milestones')
        evidence = source[source.index('500'):end if end >= 0 else len(source)]
        forged['proof']['independentQuantities'] = [dict(text=evidence, occurrence=0)]
        add(f'owner-forged-independent-{n}', source, forged)

    for code, unit, quantity in (('EUR', 'EUR.', '3 milestones'),
        ('RUB', 'руб.', '2 этапа'), ('USD', 'USD.', '3 milestones')):
        source = '500–800 ' + unit + ' ' + quantity + ' for the project.'
        payment = proof_payment(source, '500–800', ['500', '800'], maximum=800,
            currency=None, currency_tokens=())
        payment['proof']['independentQuantities'] = [dict(text=quantity, occurrence=0)]
        add('owner-omitted-' + code, source, payment)

    for unit in ('USD.', '(USD)', '(USD.)'):
        source = 'Client spend: 900 ' + unit + '\n500 fixed budget for the project.'
        payment = proof_payment(source, '500', ['500'], currency_tokens=('USD',))
        add('owner-borrowed-' + unit, source, payment)
        forged = deepcopy(payment)
        forged['proof']['independentQuantities'] = [dict(text='900 ' + unit, occurrence=0)]
        add('owner-borrowed-forged-' + unit, source, forged)

    source = 'Fixed budget: 500 for the project; USD 900 words.'
    payment = proof_payment(source, '500', ['500'], currency_tokens=('USD',))
    payment['proof']['independentQuantities'] = [dict(text='900 words', occurrence=0)]
    add('owner-no-invented-attachment-after-exclusion', source, payment)
    return rows


def compact_currency_donor_cases():
    """Independent quantities cannot detach a literal monetary prefix."""
    rows = []
    for code, symbol in (('EUR', '€'), ('USD', '$'), ('RUB', '₽')):
        for layout, newline in (('LF', '\n'), ('CRLF', '\r\n'), ('CR', '\r')):
            source = 'Fixed budget: 500' + newline + symbol + '900 spent on the prototype.'
            for declared in (False, True):
                payment = proof_payment(source, '500', ['500'], currency=code, currency_tokens=(symbol,))
                if declared:
                    payment['proof']['independentQuantities'] = [dict(text='900 spent', occurrence=0)]
                rows.append(dict(id=f'compact-currency-donor-{code}-{layout}-{declared}', source=source,
                    expected={}, expected_attempts=2,
                    prepared=dict(title='Implement project', skills=[], payment=payment)))
            payment = proof_payment(source, '500', ['500'], currency=None, currency_tokens=())
            rows.append(dict(id=f'compact-currency-donor-{code}-{layout}-correct', source=source,
                expected=dict(fixedBudget=500),
                prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def parenthesized_currency_range_cases(*, cropped=False):
    rows = []
    for code, unit in (('USD', 'USD'), ('EUR', 'EUR'), ('RUB', 'руб.')):
        for connector in ('to', '–'):
            for declared in ((False,) if cropped else (False, True)):
                expression = f'500 ({unit}) {connector} 800 ({unit})'
                source = 'Fixed budget: ' + expression + '.'
                amount = f'500 ({unit})' if cropped else expression
                payment = proof_payment(source, amount, ['500'] if cropped else ['500', '800'],
                    maximum=None if cropped else 800, currency=code,
                    currency_tokens=(unit,) if cropped else (unit, unit),
                    range_connector=connector if declared else None)
                rows.append(dict(id=f'parenthesized-range-{code}-{connector}-{declared}-{cropped}',
                    source=source, expected={} if cropped else dict(
                        fixedBudget=500, fixedBudgetMax=800, budgetCurrency=code),
                    expected_attempts=2 if cropped else 1,
                    prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def compact_currency_suffix_cases():
    rows = []
    for code, symbol in (('EUR', '€'), ('USD', '$'), ('RUB', '₽')):
        for label, gap in (('spaces', '  '), ('tab', '\t')):
            source = f'Client spend: 900{symbol}{gap}500 fixed budget.'
            for mode in ('full', 'numeric', 'correct'):
                payment = proof_payment(source, symbol + gap + '500' if mode == 'full' else '500',
                    ['500'], currency=None if mode == 'correct' else code,
                    currency_tokens=() if mode == 'correct' else (symbol,))
                rows.append(dict(id=f'compact-suffix-{code}-{label}-{mode}', source=source,
                    expected=dict(fixedBudget=500) if mode == 'correct' else {},
                    expected_attempts=1 if mode == 'correct' else 2,
                    prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def qualified_dollar_range_cases(*, cropped=False):
    """Existing supported literal dollar aliases must have one range index."""
    rows = []
    for unit in ('us$', 'US$', 'usd$', 'USD$', 'us $', 'USD $'):
        for layout in ('prefix', 'parenthesized'):
            for connector in ('to', '–'):
                left = unit + '500' if layout == 'prefix' else f'500 ({unit})'
                right = unit + '800' if layout == 'prefix' else f'800 ({unit})'
                expression = f'{left} {connector} {right}'
                source = 'Fixed project budget: ' + expression + '.'
                payment = proof_payment(source, left if cropped else expression,
                    ['500'] if cropped else ['500', '800'], maximum=None if cropped else 800,
                    currency_tokens=(unit,) if cropped else (unit, unit))
                rows.append(dict(id=f'qualified-dollar-{unit}-{layout}-{connector}-{cropped}',
                    source=source, expected={} if cropped else dict(
                        fixedBudget=500, fixedBudgetMax=800, budgetCurrency='USD'),
                    expected_attempts=2 if cropped else 1,
                    prepared=dict(title='Implement project', skills=[], payment=payment)))
    return rows


def spaced_dollar_evidence_cases():
    """The selected quote resolves ambiguous spacing; hard qualifiers remain required."""
    rows = []
    for word in ('us', 'Us', 'US', 'usd', 'USD'):
        for label, gap in (('space', ' '), ('tab', '\t')):
            unit = word + gap + '$'
            for ranged in (False, True):
                numeric = '$500 to $800' if ranged else '$500'
                source = 'This project can cost ' + word + gap + numeric + ' in total. Build a website for the team.'
                for full in (False, True):
                    payment = proof_payment(source, word + gap + numeric if full else numeric,
                        ['500', '800'] if ranged else ['500'], maximum=800 if ranged else None,
                        currency_tokens=((unit, '$') if ranged else (unit,)) if full
                            else (('$', '$') if ranged else ('$',)))
                    if full and ranged:
                        payment['proof']['currencies'][1]['occurrence'] = 1
                    accepted = full or word in ('us', 'Us')
                    expected = dict(fixedBudget=500, budgetCurrency='USD') if accepted else {}
                    if accepted and ranged:
                        expected['fixedBudgetMax'] = 800
                    rows.append(dict(id=f'spaced-dollar-{word}-{label}-{ranged}-{full}', source=source,
                        expected=expected, expected_attempts=1 if accepted else 2,
                        prepared=dict(title='Build website', skills=[], payment=payment)))
    return rows
