from uuid import UUID
import pytest
from sqlalchemy import select,func
from test_guest_sessions_http import profile_http,guest
from test_profile_http import WEB,DATA
from fitcheck_backend.storage.database import unit_of_work
from fitcheck_backend.storage.models import Job,QuotaReservation
from fitcheck_backend.storage.job_queue import JobQueue
from fitcheck_backend.storage.job_publication import JobPublication
from fitcheck_backend.api.errors import ErrorBody

pytestmark=pytest.mark.integration


def prepare(fixture):
    a,c,r,_,_=fixture;c.app.state.settings.jobs_enabled=True
    value,_=guest(c)
    headers={'Origin':WEB,'X-CSRF-Token':value['csrfToken'],'Idempotency-Key':'demo'}
    body={'mode':'guest','profile':DATA['profile'],'vacancy':DATA['vacancy'],'locale':'en'}
    return a,c,r,headers,body


def test_guest_demo_replay_has_one_reservation(profile_http):
    a,c,r,h,body=prepare(profile_http)
    first=c.post('/v1/analysis-jobs',json=body,headers=h)
    assert first.status_code==202,first.text
    assert c.post('/v1/analysis-jobs',json=body,headers=h).json()==first.json()
    assert c.post('/v1/analysis-jobs',json={**body,'locale':'ru'},headers=h).status_code==409
    with unit_of_work(a.engine) as s:
        assert s.scalar(select(func.count()).select_from(QuotaReservation))==1
        frozen=s.get(Job,UUID(first.json()['jobId'])).input
        assert frozen['envelopeVersion']==2 and frozen['mode']=='guest'
        assert frozen['profile']==DATA['profile'] and frozen['memory']==[]
    q=c.get('/v1/quota?mode=guest').json()
    assert q['operations']['analysis']==dict(limit=1,remaining=0,reserved=1,consumed=0)


def test_account_quota_reports_unlimited_and_can_be_restored_midday(profile_http):
    from fitcheck_backend.config import Settings
    from fitcheck_backend.quotas.policy import QuotaPolicy
    from fitcheck_backend.storage.quota_repository import QuotaRepository
    a,c,r,issued,_=profile_http
    unlimited=QuotaPolicy.from_settings(Settings(account_analysis_daily_limit=0))
    r.quotas.policy=unlimited
    with unit_of_work(a.engine) as s:
        repo=QuotaRepository(s)
        bucket=repo.bucket(issued.principal.owner_id,'analysis',unlimited,a.clock())
        bucket.consumed=25
    response=c.get('/v1/quota')
    assert response.status_code==200
    value=response.json()
    assert value['remaining'] is None and value['maxActiveJobs']==2
    assert value['operations']['analysis']==dict(limit=None,remaining=None,reserved=0,consumed=25)
    r.quotas.policy=QuotaPolicy.from_settings(Settings(account_analysis_daily_limit=20))
    limited=c.get('/v1/quota').json()
    assert limited['remaining']==0
    assert limited['operations']['analysis']==dict(limit=20,remaining=0,reserved=0,consumed=25)


def test_terminal_error_returns_demo_once(profile_http):
    a,c,r,h,body=prepare(profile_http)
    result=c.post('/v1/analysis-jobs',json=body,headers=h)
    assert result.status_code==202,result.text
    queue=JobQueue(a.engine);lease=queue.claim();pub=JobPublication(a.engine)
    error=ErrorBody(code='service_unavailable',message='Unavailable',requestId='test',details=[])
    assert pub.fail(lease,error)
    assert not pub.fail(lease,error)
    q=c.get('/v1/quota?mode=guest').json()['operations']['analysis']
    assert q==dict(limit=1,remaining=1,reserved=0,consumed=0)
    assert c.post('/v1/analysis-jobs',json=body,headers={**h,'Idempotency-Key':'retry'}).status_code==202


def test_guest_suggestions_have_independent_success_quota(profile_http):
    a,c,r,h,body=prepare(profile_http)
    for i in range(5):
        result=c.post('/v1/skill-suggestion-jobs?mode=guest',json={'specialization':'React','locale':'en'},headers={**h,'Idempotency-Key':str(i)})
        assert result.status_code==202,result.text
        assert JobPublication(a.engine).succeed_suggestions(JobQueue(a.engine).claim(),['React'])
    assert c.get('/v1/quota?mode=guest').json()['operations']['suggestions']['consumed']==5
    assert c.get('/v1/quota?mode=guest').json()['remaining']==1


def test_guest_success_consumes_one_demo(profile_http):
    from fitcheck_backend.analysis.service import AnalysisResult
    from fitcheck_backend.contracts.domain import FitAnalysis
    from fitcheck_backend.contracts.resources import AnalysisSnapshot
    from fitcheck_backend.jobs.envelope import decode_envelope
    a,c,r,h,body=prepare(profile_http)
    first=c.post('/v1/analysis-jobs',json=body,headers=h);assert first.status_code==202,first.text
    lease=JobQueue(a.engine).claim();e=decode_envelope('analysis',lease.input)
    snapshot=AnalysisSnapshot(profileRevision=e.profile_revision,profile=e.profile,vacancy=e.vacancy,locale=e.locale,
        promptVersion=e.versions.prompt_version,schemaVersion=e.versions.schema_version,policyVersion=e.versions.policy_version)
    identifier=JobPublication(a.engine).succeed_analysis(lease,AnalysisResult(FitAnalysis.model_validate(DATA['analysis']),snapshot))
    assert identifier
    q=c.get('/v1/quota?mode=guest').json();assert q['remaining']==0 and q['registrationRequired']
    assert q['operations']['analysis']['consumed']==1
    assert c.get('/v1/analyses/'+str(identifier)+'?mode=guest').status_code==200
    denied=c.post('/v1/analysis-jobs',json=body,headers={**h,'Idempotency-Key':'second'})
    assert denied.status_code==429 and denied.json()['error']['code']=='quota_exceeded'
    assert c.post('/v1/analysis-jobs',json=body,headers=h).json()['jobId']==first.json()['jobId']


def test_guest_concurrent_admission_and_active_cap(profile_http):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from fitcheck_backend.contracts.resources import GuestAnalysisStart,SkillSuggestionStart
    from fitcheck_backend.jobs.errors import JobError
    a,c,r,h,body=prepare(profile_http)
    from fitcheck_backend.guests.sessions import guest_cookie_name
    identity=c.app.state.auth_runtime.guests.resolve(c.cookies.get(guest_cookie_name(c.app.state.settings)))
    service=c.app.state.auth_runtime.jobs;barrier=Barrier(2)
    def start():
        barrier.wait(timeout=10)
        return service.start_analysis(identity=identity,request=GuestAnalysisStart.model_validate(body),idempotency_key='same',client_ip='127.0.0.1')
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda _:start(),range(2)))
    assert results[0].job_id==results[1].job_id
    with pytest.raises(JobError):service.start_suggestions(identity=identity,request=SkillSuggestionStart(specialization='React',locale='en'),idempotency_key='other',client_ip='127.0.0.1')


@pytest.mark.parametrize('changes', [dict(skills=['React', 'TypeScript']), dict(preferredRate=0), dict(skills=['React', 'TypeScript'], preferredRate=0)])
def test_completed_legacy_demo_replay_survives_new_readiness_rules(profile_http, changes):
    from fitcheck_backend.analysis.service import AnalysisResult
    from fitcheck_backend.contracts.domain import FreelancerProfile, Vacancy, FitAnalysis
    from fitcheck_backend.contracts.resources import AnalysisSnapshot
    from fitcheck_backend.guests.sessions import guest_cookie_name
    from fitcheck_backend.jobs.envelope import AnalysisEnvelopeV2, FrozenLimits, execution_versions
    from fitcheck_backend.storage.payloads import canonical_hash
    from fitcheck_backend.storage.profile_repository import create_profile, get_profile
    from fitcheck_backend.storage.quota_repository import QuotaRepository
    a, c, r, headers, body = prepare(profile_http)
    identity = r.guests.resolve(c.cookies.get(guest_cookie_name(r.settings)))
    profile = FreelancerProfile.model_validate({**body['profile'], **changes})
    body = {**body, 'profile': profile.model_dump(mode='json', by_alias=True),
        'vacancy': Vacancy.model_validate(body['vacancy']).model_dump(mode='json', by_alias=True)}
    # Seed an admission made by the pre-DEV-1053 service, then publish its drained
    # result. The current worker must not be used to execute the old envelope.
    versions = execution_versions('analysis').model_copy(update={'prompt_version': 'fitcheck.analysis.prompt.v3',
        'audit_prompt_version': 'fitcheck.analysis.audit.v3', 'audit_schema_version': 'fitcheck.grounding.v1'})
    with unit_of_work(a.engine) as session:
        saved = create_profile(session, identity.owner_id, profile)
        envelope = AnalysisEnvelopeV2(envelopeVersion=2, mode='guest', sessionId=identity.session_id,
            profileRevision=saved.revision, profile=profile, vacancy=body['vacancy'], locale=body['locale'], memory=[],
            versions=versions, limits=FrozenLimits(calls=r.quota_policy.analysis_calls, tokens=r.quota_policy.analysis_tokens, usd=r.quota_policy.analysis_usd))
        job = Job(owner_id=identity.owner_id, type='analysis', idempotency_key=headers['Idempotency-Key'],
            request_hash=canonical_hash({'type': 'analysis', 'input': body}), input=envelope.model_dump(mode='json', by_alias=True))
        session.add(job); session.flush()
        job_id = job.id
        QuotaRepository(session).reserve_job(identity.owner_id, job.id, 'analysis', r.quota_policy, a.clock())
    lease = JobQueue(a.engine).claim()
    snapshot = AnalysisSnapshot(profileRevision=saved.revision, profile=profile, vacancy=envelope.vacancy, locale=envelope.locale,
        promptVersion=versions.prompt_version, schemaVersion=versions.schema_version, policyVersion=versions.policy_version)
    analysis_id = JobPublication(a.engine).succeed_analysis(lease, AnalysisResult(FitAnalysis.model_validate(DATA['analysis']), snapshot))
    before = c.get('/v1/quota?mode=guest').json()
    assert before['operations']['analysis']['consumed'] == 1
    replay = c.post('/v1/analysis-jobs', json=body, headers=headers)
    assert replay.status_code == 202, replay.text
    assert replay.json() == dict(jobId=str(job_id), type='analysis', status='succeeded')
    result = c.get(f'/v1/jobs/{job_id}?mode=guest').json()
    assert result['analysisId'] == str(analysis_id)
    assert result['result']['snapshot']['profile'] == body['profile']
    assert c.post('/v1/analysis-jobs', json={**body, 'locale': 'ru'}, headers=headers).status_code == 409
    assert c.post('/v1/analysis-jobs', json=body, headers={**headers, 'Idempotency-Key': 'new'}).status_code == 400
    assert c.post('/v1/analysis-jobs', json=body, headers={**headers, 'X-CSRF-Token': 'wrong'}).status_code == 403
    assert c.get('/v1/quota?mode=guest').json() == before
    with unit_of_work(a.engine) as session:
        assert session.scalar(select(func.count()).select_from(Job)) == 1
        assert get_profile(session, identity.owner_id) == saved


@pytest.mark.parametrize('changes', [dict(skills=['React', 'TypeScript']), dict(skills=['React', 'react', 'TypeScript']), dict(preferredRate=0)])
def test_new_guest_analysis_still_requires_a_ready_profile(profile_http, changes):
    from fitcheck_backend.guests.sessions import guest_cookie_name
    from fitcheck_backend.storage.profile_repository import get_profile
    a, c, r, headers, body = prepare(profile_http)
    identity = r.guests.resolve(c.cookies.get(guest_cookie_name(r.settings)))
    before = c.get('/v1/quota?mode=guest').json()
    response = c.post('/v1/analysis-jobs', json={**body, 'profile': {**body['profile'], **changes}}, headers=headers)
    assert response.status_code == 400, response.text
    assert c.get('/v1/quota?mode=guest').json() == before
    with unit_of_work(a.engine) as session:
        assert get_profile(session, identity.owner_id) is None
        assert session.scalar(select(func.count()).select_from(Job)) == 0


@pytest.mark.parametrize("query", ["", "?mode=guest"])
def test_guest_can_poll_admitted_job_after_guest_mode_is_disabled(profile_http, query):
    auth, client, _, headers, body = prepare(profile_http)
    client.cookies.delete('__Host-fitcheck_session')
    admitted = client.post('/v1/analysis-jobs', json=body, headers=headers)
    assert admitted.status_code == 202, admitted.text
    path = f"/v1/jobs/{admitted.json()['jobId']}{query}"
    client.app.state.settings.guest_enabled = False
    queued = client.get(path)
    assert queued.status_code == 200, queued.text
    assert queued.json()['status'] == 'queued'
    lease = JobQueue(auth.engine).claim()
    assert JobPublication(auth.engine).fail(
        lease, ErrorBody(code='service_unavailable', message='Unavailable', requestId='test', details=[])
    )
    assert client.get(path).json()['status'] == 'failed'
    assert client.post('/v1/analysis-jobs', json=body, headers=headers).status_code == 403
    client.cookies.delete('__Host-fitcheck_guest')
    assert client.get(path).status_code == 401
