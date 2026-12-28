import pytest

from test_profile_http import profile_http, WEB
from fitcheck_backend.storage.database import unit_of_work
from fitcheck_backend.storage.models import User

pytestmark = pytest.mark.integration
TEXT = 'Lead Generation\nFind business leads for the marketing team.\nBudget: €250–750\nSkills: Lead generation, Cold outreach'


def test_text_extraction_returns_editable_vacancy_and_preserves_draft(profile_http):
    _, client, _, _, headers = profile_http
    result = client.post('/v1/extractions', headers=headers, json={'type': 'text', 'text': TEXT})
    assert result.status_code == 200, result.text
    vacancy = result.json()['vacancy']
    assert vacancy['id']
    assert vacancy['title'] == 'Lead Generation'
    assert vacancy['skills'] == ['Lead generation', 'Cold outreach']
    assert vacancy['fixedBudget'] == 250 and vacancy['fixedBudgetMax'] == 750
    assert vacancy['budgetCurrency'] == 'EUR'
    assert 'url' not in vacancy and 'proposalCount' not in vacancy
    assert vacancy['provenance']['fixedBudget'] == 'text'
    assert result.headers['cache-control'] == 'no-store'
    assert client.get('/v1/draft').json() is None
    vacancy['description'] = 'User corrected requirements before submitting the analysis.'
    assert client.put('/v1/draft', headers=headers, json={'vacancy': vacancy, 'locale': 'en'}).status_code == 200
    assert client.get('/v1/draft').json()['vacancy'] == vacancy


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('source,payment,expected', [
    ('Build a production API. Бюджет от 50 000 до 80 000 ₽',
        dict(kind='fixed', minimum=50000, maximum=80000, currency='RUB', evidence='50 000'),
        dict(fixedBudget=50000, fixedBudgetMax=80000, budgetCurrency='RUB')),
    ('Build a production API. Budget: $500 to $800',
        dict(kind='fixed', minimum=500, maximum=800, currency='USD', evidence='$500'),
        dict(fixedBudget=500, fixedBudgetMax=800, budgetCurrency='USD')),
    ('Build a production API.\nHourly rate:\n$25–50',
        dict(kind='hourly', minimum=25, maximum=50, currency='USD', evidence='$25'),
        dict(hourlyRateMin=25, hourlyRateMax=50, budgetCurrency='USD')),
    ('Build a dashboard that analyzes hourly sales trends for a budget of $500.',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'),
        dict(fixedBudget=500, budgetCurrency='USD')),
    ('Build a production API. Budget: C$500',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'), {}),
    ('Build a production API. Budget: AU$500',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'), {}),
    ('Build a production API.\nПочасовая ставка:\nот 2000 до 3000 ₽',
        dict(kind='hourly', minimum=2000, maximum=3000, currency='RUB', evidence='2000'),
        dict(hourlyRateMin=2000, hourlyRateMax=3000, budgetCurrency='RUB')),
    ('Build a production API.\nPay per month:\n$500',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'), {}),
    ('Build a production API. Budget: 500–800 USD.',
        dict(kind='fixed', minimum=500, maximum=800, currency='USD', evidence='500'),
        dict(fixedBudget=500, fixedBudgetMax=800, budgetCurrency='USD')),
    ('Build a production API. Budget: 500 EUR.',
        dict(kind='fixed', minimum=500, maximum=None, currency='EUR', evidence='500'),
        dict(fixedBudget=500, budgetCurrency='EUR')),
    ('Build a production API. Budget: 500 RUB.',
        dict(kind='fixed', minimum=500, maximum=None, currency='RUB', evidence='500'),
        dict(fixedBudget=500, budgetCurrency='RUB')),
    ('Build a dashboard with a $500 budget.',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'),
        dict(fixedBudget=500, budgetCurrency='USD')),
    ('Budget: $500\nAPI integration required for the sales team.',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'),
        dict(fixedBudget=500, budgetCurrency='USD')),
    ('Build a production API. Budget: USD 500k',
        dict(kind='fixed', minimum=500000, maximum=None, currency='USD', evidence='500'),
        dict(fixedBudget=500000, budgetCurrency='USD')),
    ('Build a production API. Budget: $5k–$10k',
        dict(kind='fixed', minimum=5000, maximum=10000, currency='USD', evidence='$5'),
        dict(fixedBudget=5000, fixedBudgetMax=10000, budgetCurrency='USD')),
    ('Build a production API. Budget: USD 500k',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='500'), {}),
    ('Build a production API. Budget: $5k–$10k',
        dict(kind='fixed', minimum=5, maximum=None, currency='USD', evidence='$5'), {}),
    ('Build a production API. Бюджет: 50–80 тыс. ₽',
        dict(kind='fixed', minimum=50000, maximum=80000, currency='RUB', evidence='50–80'),
        dict(fixedBudget=50000, fixedBudgetMax=80000, budgetCurrency='RUB')),
    ('Build a production API. Budget: $5–10k',
        dict(kind='fixed', minimum=5000, maximum=10000, currency='USD', evidence='$5'),
        dict(fixedBudget=5000, fixedBudgetMax=10000, budgetCurrency='USD')),
    ('Build a production API. Budget: 500–800\nUSD',
        dict(kind='fixed', minimum=500, maximum=800, currency='USD', evidence='500–800'),
        dict(fixedBudget=500, fixedBudgetMax=800, budgetCurrency='USD')),
    ('Build a production API. Budget: AU $500',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'), {}),
    ('Build a production API. Budget: CA $500',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'), {}),
    ('Build a production API. Budget: NZ $500',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'), {}),
    ('Build a $500 API integration for the sales team.',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'),
        dict(fixedBudget=500, budgetCurrency='USD')),
    ('Build a production API.\nHourly rate:\napproximately $25–50',
        dict(kind='hourly', minimum=25, maximum=50, currency='USD', evidence='$25'),
        dict(hourlyRateMin=25, hourlyRateMax=50, budgetCurrency='USD')),
    ('Build a production API.\nPay per month:\nabout $500',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'), {}),
    ('Build a production API. Budget: $5–10k',
        dict(kind='fixed', minimum=5, maximum=10000, currency='USD', evidence='$5'), {}),
    ('Build a production API. Budget: 500–800\nUSD',
        dict(kind='fixed', minimum=500, maximum=800, currency=None, evidence='500–800'), {}),
    ('Build a production API.\nHourly rate:\nFixed budget: $500',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'),
        dict(fixedBudget=500, budgetCurrency='USD')),
    ('Build a production API.\nHourly rate:\nFixed budget: $500',
        dict(kind='hourly', minimum=500, maximum=None, currency='USD', evidence='$500'), {}),
    ('Budget: $500\nPHP experience is required for the project.',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'),
        dict(fixedBudget=500, budgetCurrency='USD')),
    ('Build a production API. Budget: MXN $500',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'), {}),
    ('Build a production API. Budget: ARS $500',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'), {}),
    ('Build a production API. Budget: R$500',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'), {}),
    ('Build a production API.\nper hour\n$25–50',
        dict(kind='hourly', minimum=25, maximum=50, currency='USD', evidence='$25'),
        dict(hourlyRateMin=25, hourlyRateMax=50, budgetCurrency='USD')),
    ('Build a production API.\nper hour\n$25–50',
        dict(kind='fixed', minimum=25, maximum=50, currency='USD', evidence='$25'), {}),
    ('Build a production API.\nBudget: 25–50\nUSD per hour',
        dict(kind='hourly', minimum=25, maximum=50, currency='USD', evidence='25'),
        dict(hourlyRateMin=25, hourlyRateMax=50, budgetCurrency='USD')),
    ('Build a production API.\nBudget: 25–50\n₽ в час',
        dict(kind='hourly', minimum=25, maximum=50, currency='RUB', evidence='25'),
        dict(hourlyRateMin=25, hourlyRateMax=50, budgetCurrency='RUB')),
    ('Build a production API.\nBudget: 25–50\nUSD/hr',
        dict(kind='hourly', minimum=25, maximum=50, currency='USD', evidence='25'),
        dict(hourlyRateMin=25, hourlyRateMax=50, budgetCurrency='USD')),
    ('Build a production API.\nBudget: 25–50\nUSD per hour',
        dict(kind='fixed', minimum=25, maximum=50, currency=None, evidence='25'), {}),
    ('Build a production API.\nClient spend:\nUSD\nFixed budget: 500',
        dict(kind='fixed', minimum=500, maximum=None, currency=None, evidence='500'), dict(fixedBudget=500)),
    ('Build a production API.\nClient spend:\nUSD\nFixed budget: 500',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='500'), {}),
    ('Build a $500 PHP integration for the sales team.',
        dict(kind='fixed', minimum=500, maximum=None, currency='USD', evidence='$500'),
        dict(fixedBudget=500, budgetCurrency='USD')),
    ('Build a production API. Budget: 500\nPHP per hour',
        dict(kind='fixed', minimum=500, maximum=None, currency=None, evidence='500'), {}),
])
def test_review_payment_examples_through_http(profile_http, monkeypatch, ai_extraction, mode, source, payment, expected):
    import json
    from fitcheck_backend.llm.types import ProviderReply
    from test_guest_sessions_http import guest
    _, client, runtime, _, headers = profile_http
    if mode == 'guest':
        session, _ = guest(client)
        headers = {'Origin': WEB, 'X-CSRF-Token': session['csrfToken']}

    async def captured(**kwargs):
        ai_extraction.append(kwargs)
        # Invalid payment requires a corrected second provider reply.
        output = dict(title='Build API', skills=['Python'], payment=payment if len(ai_extraction) == 1 else None)
        return ProviderReply(json.dumps(output), 100, 40, None, None)

    adapter = runtime.extraction.text_extractor.__self__.structured.gateway.adapter
    monkeypatch.setattr(adapter, 'complete', captured)
    result = client.post('/v1/extractions', params={'mode': mode}, headers=headers,
        json={'type': 'text', 'text': source})
    assert result.status_code == 200, result.text
    vacancy = result.json()['vacancy']
    money_keys = {'fixedBudget', 'fixedBudgetMax', 'hourlyRateMin', 'hourlyRateMax', 'budgetCurrency'}
    assert {key: vacancy[key] for key in money_keys if key in vacancy} == expected
    assert vacancy['description'] == source
    assert len(ai_extraction) == (1 if expected else 2)


def test_url_extraction_preserves_final_source_and_competition(profile_http, monkeypatch):
    from fitcheck_backend.extraction.network import PublicPageResponse
    _, client, runtime, _, headers = profile_http
    def fetch(url):
        return PublicPageResponse('https://jobs.example/final', 'text/plain',
            TEXT + '\nProposals: 248\nAverage bid: $500')
    monkeypatch.setattr(runtime.extraction, 'fetch_page', fetch)
    result = client.post('/v1/extractions', headers=headers, json={'type': 'url', 'url': 'https://jobs.example/initial'})
    assert result.status_code == 200, result.text
    vacancy = result.json()['vacancy']
    assert vacancy['url'] == 'https://jobs.example/final'
    assert vacancy['proposalCount'] == 248 and vacancy['averageBid'] == 500
    assert vacancy['averageBidCurrency'] == 'USD'
    assert vacancy['fixedBudget'] == 250 and vacancy['budgetCurrency'] == 'EUR'


def test_url_extraction_returns_clean_requirements_before_field_extraction(profile_http, monkeypatch):
    from fitcheck_backend.extraction.network import PublicPageResponse
    _, client, runtime, _, headers = profile_http

    def fetch(url):
        return PublicPageResponse(url, 'text/html', '''<html><body>
            <div>Hire freelancers Log In Post a Project</div>
            <article><h1>Python workflows</h1><h2>Requirements</h2>
            <p>Build reliable Python workflows for our operations team.</p>
            <h3>Budget: €250–750</h3>
            <div role="navigation"><p>Budget: $9000</p><p>Proposals: 999</p>
            <ul class="skills"><li>Docker</li></ul></div></article>
            </body></html>''')

    monkeypatch.setattr(runtime.extraction, 'fetch_page', fetch)
    response = client.post('/v1/extractions', headers=headers,
        json={'type': 'url', 'url': 'https://jobs.example/task'})
    assert response.status_code == 200, response.text
    vacancy = response.json()['vacancy']
    assert vacancy['description'] == ('Requirements\n'
        'Build reliable Python workflows for our operations team.\nBudget: €250–750')
    assert vacancy['fixedBudget'] == 250 and vacancy['fixedBudgetMax'] == 750
    assert vacancy['budgetCurrency'] == 'EUR' and vacancy['skills'] == ['Python']
    assert 'proposalCount' not in vacancy


def test_auth_and_csrf_guard_all_extraction_before_network(profile_http, monkeypatch):
    a, client, runtime, issued, headers = profile_http
    def unexpected(_):
        pytest.fail('Denied extraction must not fetch a page')
    monkeypatch.setattr(runtime.extraction, 'fetch_page', unexpected)
    request = {'type': 'url', 'url': 'https://jobs.example/task'}
    assert client.post('/v1/extractions', json=request).status_code == 403
    assert client.post('/v1/extractions', headers={**headers, 'Origin': 'https://evil.example'}, json=request).status_code == 403
    client.cookies.clear()
    assert client.post('/v1/extractions', headers=headers, json=request).status_code == 401
    client.cookies.set('__Host-fitcheck_session', issued.token)
    with unit_of_work(a.engine) as session:
        session.get(User, issued.principal.user_id).email_verified_at = None
    assert client.post('/v1/extractions', headers=headers, json=request).status_code == 403


@pytest.mark.parametrize('code,status', [('blocked_address',403), ('timeout',504),
    ('unsupported_content',415), ('response_too_large',413), ('fetch_failed',502)])
def test_network_errors_are_safe_and_allow_manual_input(profile_http, monkeypatch, code, status):
    from fitcheck_backend.extraction.errors import ExtractionError
    _, client, runtime, _, headers = profile_http
    def failed(_):
        raise ExtractionError(code) from RuntimeError('password=private-secret')
    monkeypatch.setattr(runtime.extraction, 'fetch_page', failed)
    result = client.post('/v1/extractions', headers=headers, json={'type': 'url', 'url': 'https://jobs.example/task'})
    assert result.status_code == status and result.json()['error']['code'] == code
    assert 'private-secret' not in result.text
    assert result.json()['error']['requestId'] == result.headers['x-request-id']
    assert client.post('/v1/extractions', headers=headers, json={'type':'text', 'text':TEXT}).status_code == 200


@pytest.mark.parametrize('body', [{'type':'text','text':'Short\nNo content'},
    {'type':'url','url':'file:///etc/passwd'}, {'type':'text','text':TEXT,'ownerId':'other'},
    {'type':'text','text':'x' * 20001}])
def test_invalid_input_and_insufficient_content(profile_http, body):
    _, client, _, _, headers = profile_http
    result = client.post('/v1/extractions', headers=headers, json=body)
    assert result.status_code == 400, result.text


def test_extraction_rate_limits_survive_failed_fetches(profile_http, monkeypatch):
    from fitcheck_backend.extraction.errors import ExtractionError
    _, client, runtime, _, headers = profile_http
    def failed(_):
        raise ExtractionError('fetch_failed')
    monkeypatch.setattr(runtime.extraction, 'fetch_page', failed)
    body = {'type':'url', 'url':'https://jobs.example/task'}
    for _ in range(30):
        assert client.post('/v1/extractions', headers=headers, json=body).status_code == 502
    limited = client.post('/v1/extractions', headers=headers, json=body)
    assert limited.status_code == 429 and int(limited.headers['retry-after']) > 0


@pytest.fixture(autouse=True)
def ai_extraction(profile_http, monkeypatch):
    """Use the real structured executor and ledger; replace only external I/O."""
    import json
    from decimal import Decimal
    from fitcheck_backend.extraction.ai import TextExtractor, extraction_policy
    from fitcheck_backend.extraction.fields import extract_description_fields
    from fitcheck_backend.llm.gateway import ProviderGateway
    from fitcheck_backend.llm.types import ProviderReply
    from fitcheck_backend.llm.pricing import RATE_VERSION
    from fitcheck_backend.storage.provider_repository import ProviderLedger
    from fitcheck_backend.quotas.policy import QuotaPolicy
    a, _, runtime, _, _ = profile_http
    calls = []
    class CapturedAdapter:
        def available(self): return True
        async def complete(self, **kwargs):
            calls.append(kwargs)
            source = json.loads(kwargs['messages'][1]['content'])['text']
            fields = extract_description_fields(source)
            hourly = 'hourlyRateMin' in fields
            minimum = fields.get('hourlyRateMin' if hourly else 'fixedBudget')
            maximum = fields.get('hourlyRateMax' if hourly else 'fixedBudgetMax')
            payment = None if minimum is None and maximum is None else dict(kind='hourly' if hourly else 'fixed',
                minimum=minimum, maximum=maximum, currency=fields.get('budgetCurrency'), evidence=source)
            output = dict(title=source.splitlines()[0][:300], skills=fields['skills'], payment=payment)
            return ProviderReply(json.dumps(output), 100, 40, Decimal('0.00003'), 'USD',
                cached_input_tokens=0, cache_write_tokens=0, cost_basis='estimated', rate_version=RATE_VERSION,
                service_tier='default', processing_region='global', response_model='gpt-6-luna')
    gateway = ProviderGateway(CapturedAdapter(), ProviderLedger(a.engine, policy=QuotaPolicy.from_settings(runtime.settings), clock=a.clock))
    monkeypatch.setattr(runtime.extraction, 'text_extractor', TextExtractor(gateway, extraction_policy()).extract)
    return calls


def test_text_extraction_failure_keeps_draft_and_retry_succeeds(profile_http, monkeypatch, ai_extraction):
    from fitcheck_backend.llm.errors import LlmError
    _, client, runtime, _, headers = profile_http
    extractor = runtime.extraction.text_extractor
    async def failed(*args): raise LlmError('upstream')
    monkeypatch.setattr(runtime.extraction, 'text_extractor', failed)
    body = {'type': 'text', 'text': TEXT}
    response = client.post('/v1/extractions', headers=headers, json=body)
    assert response.status_code == 502 and response.json()['error']['code'] == 'upstream'
    assert client.get('/v1/draft').json() is None
    assert client.get('/v1/quota').json()['operations']['extraction']['consumed'] == 0
    monkeypatch.setattr(runtime.extraction, 'text_extractor', extractor)
    assert client.post('/v1/extractions', headers=headers, json=body).status_code == 200
    assert len(ai_extraction) == 1
    assert client.get('/v1/quota').json()['operations']['analysis']['consumed'] == 0


def test_raw_source_survives_corrected_draft_and_reload(profile_http):
    _, client, _, _, headers = profile_http
    vacancy = client.post('/v1/extractions', headers=headers, json={'type': 'text', 'text': TEXT}).json()['vacancy']
    vacancy['description'] = 'Corrected task requirements.'
    body = {'vacancy': vacancy, 'locale': 'en', 'rawSource': TEXT}
    assert client.put('/v1/draft', headers=headers, json=body).status_code == 200
    assert client.get('/v1/draft').json() == body


def test_legacy_direct_vacancy_drafts_remain_readable(profile_http):
    from fitcheck_backend.storage.models import Draft
    from test_profile_http import DATA
    a, client, _, issued, _ = profile_http
    with unit_of_work(a.engine) as session:
        session.add(Draft(owner_id=issued.principal.owner_id, vacancy=DATA['vacancy'], locale='en'))
    assert client.get('/v1/draft').json() == {'vacancy': DATA['vacancy'], 'locale': 'en'}


def test_ai_budget_is_checked_before_provider_and_returns_extraction_slot(profile_http, ai_extraction):
    from dataclasses import replace
    from decimal import Decimal
    _, client, runtime, _, headers = profile_http
    ledger = runtime.extraction.text_extractor.__self__.structured.gateway.ledger
    ledger.policy = replace(ledger.policy, extraction_usd=Decimal('0.000000001'))
    result = client.post('/v1/extractions', headers=headers, json={'type': 'text', 'text': TEXT})
    assert result.status_code == 429 and result.json()['error']['code'] == 'budget_exceeded'
    assert ai_extraction == []
    assert client.get('/v1/quota').json()['operations']['extraction']['consumed'] == 0


def test_older_client_preserves_source_but_new_task_does_not_inherit_it(profile_http):
    from test_profile_http import DATA
    from fitcheck_backend.contracts.domain import Vacancy
    from fitcheck_backend.storage.models import Draft
    a, client, _, issued, headers = profile_http
    original = {**DATA['vacancy'], 'id': 'source-task'}
    initial = {'vacancy': original, 'locale': 'en', 'rawSource': TEXT}
    assert client.put('/v1/draft', headers=headers, json=initial).status_code == 200
    corrected = {**original, 'description': 'Corrected by an older website without rawSource support.'}
    saved = client.put('/v1/draft', headers=headers, json={'vacancy': corrected, 'locale': 'en'})
    assert saved.status_code == 200 and saved.json()['rawSource'] == TEXT
    assert client.get('/v1/draft').json()['rawSource'] == TEXT
    with unit_of_work(a.engine) as session:
        row = session.get(Draft, issued.principal.owner_id)
        # The previous API's strict Vacancy reader can still open this row.
        assert Vacancy.model_validate(row.vacancy).description == corrected['description']
    cleared = client.put('/v1/draft', headers=headers, json={'vacancy': corrected, 'locale': 'en', 'rawSource': ''})
    assert cleared.status_code == 200 and 'rawSource' not in cleared.json()
    client.put('/v1/draft', headers=headers, json=initial)
    changed = client.put('/v1/draft', headers=headers, json={'vacancy': {**corrected, 'id': 'new-task'}, 'locale': 'en'})
    assert changed.status_code == 200 and 'rawSource' not in changed.json()
