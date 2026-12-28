import pytest

from payment_stability_cases import review_regression_cases, stability_cases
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
@pytest.mark.parametrize('case', __import__('payment_evaluation').cases() + stability_cases() + review_regression_cases(), ids=lambda c:c['id'])
def test_prepared_payment_contract_through_http(profile_http, monkeypatch, ai_extraction, mode, case):
    """B: a supplied correct response exercises the real API, gateway and ledger."""
    import json
    from fitcheck_backend.llm.types import ProviderReply
    from test_guest_sessions_http import guest
    _, client, runtime, _, headers = profile_http
    if mode == 'guest':
        session, _ = guest(client)
        headers = {'Origin': WEB, 'X-CSRF-Token': session['csrfToken']}
    async def captured(**kwargs):
        ai_extraction.append(kwargs)
        return ProviderReply(json.dumps(case['prepared']),100,40,None,None)
    adapter=runtime.extraction.text_extractor.__self__.structured.gateway.adapter
    monkeypatch.setattr(adapter,'complete',captured)
    source=case['source'] if len(case['source'])>=30 else 'Project requirements:\n'+case['source']
    result=client.post('/v1/extractions',params={'mode':mode},headers=headers,
        json={'type':'text','text':source})
    assert result.status_code==200,result.text
    vacancy=result.json()['vacancy']
    from payment_evaluation import money
    assert money(vacancy)==case['expected'] and vacancy['description']==source
    assert len(ai_extraction)==1
    assert not {'payment','proof'} & vacancy.keys()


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
            from payment_evaluation import cases
            output = next((c['prepared'] for c in cases() if c['source']==source), None)
            assert output is not None, 'Unexpected test input requires an explicit prepared reply'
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


def test_invalid_payment_exhaustion_preserves_draft_quota_and_provider_cost(profile_http,monkeypatch,ai_extraction):
    import json
    from dataclasses import replace
    from decimal import Decimal
    from sqlalchemy import select
    from fitcheck_backend.storage.models import ProviderCall
    a,client,runtime,_,headers=profile_http
    adapter=runtime.extraction.text_extractor.__self__.structured.gateway.adapter
    original=adapter.complete
    async def invalid(**kwargs):
        reply=await original(**kwargs)
        content=json.loads(reply.content);content['payment']['minimum']=999
        return replace(reply,content=json.dumps(content))
    monkeypatch.setattr(adapter,'complete',invalid)
    result=client.post('/v1/extractions',headers=headers,json={'type':'text','text':TEXT})
    assert result.status_code==200,result.text
    vacancy=result.json()['vacancy']
    assert vacancy['title']=='Lead Generation' and vacancy['skills']==['Lead generation','Cold outreach']
    assert not {'fixedBudget','fixedBudgetMax','budgetCurrency'} & vacancy.keys()
    assert len(ai_extraction)==2
    assert client.get('/v1/quota').json()['operations']['extraction']['consumed']==1
    with unit_of_work(a.engine) as session:
        calls=session.scalars(select(ProviderCall).where(ProviderCall.operation=='extraction.text')).all()
        assert len(calls)==2 and all(c.state=='failed' and c.error_code=='invalid_output' for c in calls)
        assert sum(c.cost for c in calls)==Decimal('0.00006')
