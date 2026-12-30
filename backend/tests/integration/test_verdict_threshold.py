"""Personal selection never rewrites the analysis or submits provider work."""
from uuid import UUID

import pytest
from sqlalchemy import select, func
from test_history_http import profile_http, seed
from test_profile_http import WEB
from fitcheck_backend.storage.database import unit_of_work
from fitcheck_backend.storage.models import AnalysisRecord, Job, ProviderCall, QuotaReservation

pytestmark = pytest.mark.integration


@pytest.mark.parametrize('locale', ['ru', 'en'])
def test_threshold_persistence_full_history_filters_and_immutable_results(profile_http, locale):
    a, client, runtime, issued, headers = profile_http
    ids = seed(profile_http, count=4, score=82, threshold=70)
    target = '/v1/analyses/' + ids[0]
    assert client.put(target + '/application-status', json={'applicationStatus': 'applied'}, headers=headers).status_code == 200
    assert client.put(target + '/feedback', json={'correctedScore': 75, 'note': 'Keep this'}, headers=headers).status_code == 200
    original = client.get(target).json()
    page = client.get('/v1/history', params={'limit': 1, 'verdict': 'GO'}).json()
    assert len(page['items']) == 1 and page['suitableCount'] == 4
    assert page['nextCursor'] and page['currentVerdictThreshold'] == 70
    def counts():
        with unit_of_work(a.engine) as session:
            return [session.scalar(select(func.count()).select_from(model)) for model in (Job, ProviderCall, QuotaReservation)]
    before = counts()
    assert client.put('/v1/preferences', json={'locale': locale}, headers=headers).status_code == 200
    assert client.put('/v1/preferences', json={'verdictThreshold': 90}, headers=headers).json() == {'locale': locale, 'verdictThreshold': 90}
    page90 = client.get('/v1/history', params={'verdict': 'GO'}).json()
    assert page90['items'] == [] and page90['suitableCount'] == 0
    assert page90['currentVerdictThreshold'] == 90
    assert client.get('/v1/history', params={'verdict': 'GO', 'cursor': page['nextCursor']}).status_code == 400
    assert client.get('/v1/history', params={'verdict': 'NO_GO', 'applicationStatus': 'applied'}).json()['items'] == [original]
    assert client.get(target).json() == original
    # An old language-only client must not reset the stored personal threshold.
    assert client.put('/v1/preferences', json={'locale': locale}, headers=headers).json()['verdictThreshold'] == 90
    second = runtime.portal.issue("profile")
    client.cookies.set('__Host-fitcheck_session', second.token)
    second_headers = {'Origin': WEB, 'X-CSRF-Token': second.csrf_token}
    assert client.get('/v1/preferences').json()['verdictThreshold'] == 90
    assert client.put('/v1/preferences', json={'locale': locale, 'verdictThreshold': 70}, headers=second_headers).status_code == 200
    restored = client.get('/v1/history', params={'verdict': 'GO', 'applicationStatus': 'applied'}).json()
    assert restored['items'] == [original] and restored['suitableCount'] == 4
    assert restored['currentVerdictThreshold'] == 70
    assert client.get(target).json() == original
    assert counts() == before


def test_admission_freezes_threshold_and_idempotent_replay_retains_it(profile_http):
    a, client, _, _, headers = profile_http
    identifier = seed(profile_http)[0]
    client.app.state.settings.jobs_enabled = True
    assert client.put('/v1/preferences', json={'locale': 'en', 'verdictThreshold': 90}, headers=headers).status_code == 200
    path = '/v1/analyses/' + identifier + '/reanalyses'
    request_headers = {**headers, 'Idempotency-Key': 'frozen-threshold'}
    response = client.post(path, headers=request_headers)
    assert response.status_code == 202, response.text
    job_id = UUID(response.json()['jobId'])
    assert client.put('/v1/preferences', json={'locale': 'en', 'verdictThreshold': 50}, headers=headers).status_code == 200
    assert client.post(path, headers=request_headers).json() == response.json()
    with unit_of_work(a.engine) as session:
        assert session.get(Job, job_id).input['verdictThreshold'] == 90
    new = client.post(path, headers={**headers, 'Idempotency-Key': 'new-threshold'})
    assert new.status_code == 202, new.text
    with unit_of_work(a.engine) as session:
        assert session.get(Job, UUID(new.json()['jobId'])).input['verdictThreshold'] == 50


def test_lower_threshold_selects_original_no_go_and_includes_exact_boundary(profile_http):
    _, client, _, _, headers = profile_http
    identifier = seed(profile_http, verdict='NO_GO', score=60, threshold=70)[0]
    original = client.get('/v1/analyses/' + identifier).json()
    for threshold, selected in [(50, True), (60, True), (65, False)]:
        assert client.put('/v1/preferences', json={'locale': 'en', 'verdictThreshold': threshold}, headers=headers).status_code == 200
        page = client.get('/v1/history', params={'verdict': 'GO'}).json()
        assert page['items'] == ([original] if selected else [])
        assert page['suitableCount'] == int(selected)
        assert client.get('/v1/analyses/' + identifier).json() == original
