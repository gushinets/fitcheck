import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from fitcheck_backend.api.app import create_app
from fitcheck_backend.api.runtime import AuthRuntime
from fitcheck_backend.config import Settings
from portal_http_fixtures import SETTINGS, SeededPortal

pytestmark=pytest.mark.integration
WEB='https://web.example.com'
PASSWORD='correct horse battery'


@pytest.fixture
def http_auth(auth_components):
    a=auth_components
    s=Settings(env='production',auth_enabled=True,auth_secret='78'*32,auth_web_base_url=WEB,
        database_url=a.engine.url.render_as_string(hide_password=False),allowed_origins=[WEB], **SETTINGS)
    runtime=AuthRuntime(s,engine=a.engine,mailer=a.mailer,clock=a.clock)
    runtime.portal=SeededPortal(runtime)
    with TestClient(create_app(s,auth_runtime=runtime),base_url='https://api.example.com') as c:
        yield a,c,runtime


def test_auth_readiness_requires_db_and_schema_head(http_auth):
    a,c,runtime=http_auth
    ready=c.get('/health/ready')
    assert ready.status_code==200 and ready.json()['stage']=='auth_storage'
    assert ready.json()['dependencies']['portal']=='configured'
    with a.engine.begin() as conn:conn.execute(text("UPDATE alembic_version SET version_num='invalid'"))
    try:
        assert c.get('/health/ready').status_code==503
        assert c.get('/health/live').status_code==200
    finally:
        with a.engine.begin() as conn:conn.execute(text("UPDATE alembic_version SET version_num='0018'"))


def test_ready_db_unavailable_does_not_fail_liveness(http_auth):
    from fitcheck_backend.storage.database import create_engine
    a,c,runtime=http_auth
    previous=runtime.engine
    bad=create_engine(Settings(database_url='postgresql://fake:private-password@127.0.0.1:1/fitcheck_test'))
    runtime.engine=bad
    try:
        result=c.get('/health/ready')
        assert result.status_code==503 and 'private-password' not in result.text
        assert c.get('/health/live').status_code==200
    finally:
        runtime.engine=previous
        bad.dispose()


def test_origin_and_csrf_protect_logout_and_deletion(http_auth):
    _, client, runtime = http_auth
    issued = runtime.portal.issue("account")
    client.cookies.set("__Host-fitcheck_session", issued.token)
    headers = {"Origin": WEB, "X-CSRF-Token": issued.csrf_token}
    assert client.post("/v1/auth/logout", headers={"Origin": WEB}).status_code == 403
    assert client.post("/v1/auth/logout", headers={**headers, "Origin": "https://wrong.example"}).status_code == 403
    assert client.request("DELETE", "/v1/me", headers=headers, json={"password": "old"}).status_code == 400
    assert client.request("DELETE", "/v1/me", headers=headers, json={"confirm": True}).status_code == 204
    assert client.get("/v1/me").status_code == 401


def test_legacy_credentials_and_recovery_paths_are_retired(http_auth):
    _, client, _ = http_auth
    for action in ("register", "login", "verify-email", "verify-email/request",
                   "password-reset/request", "password-reset/confirm"):
        response = client.post("/v1/auth/" + action, json={"email": "legacy@example.com", "password": PASSWORD})
        assert response.status_code == 404
    assert client.get("/v1/me").status_code == 401
