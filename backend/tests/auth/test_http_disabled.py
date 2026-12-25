from fastapi.testclient import TestClient
from fitcheck_backend.api.app import create_app
from fitcheck_backend.config import Settings


def test_disabled_auth_routes_are_safe_503_without_database():
    with TestClient(create_app(Settings())) as client:
        for method, path in [
            ('get', '/v1/auth/csrf'), ('get', '/v1/auth/session'), ('get', '/v1/me'),
            ('get', '/v1/auth/config'), ('post', '/v1/auth/portal/start'),
            ('post', '/v1/auth/portal/exchange'), ('post', '/v1/auth/logout'), ('delete', '/v1/me'),
        ]:
            response = client.request(method, path)
            assert response.status_code == 503
            assert response.json()['error']['code'] == 'service_unavailable'
            assert response.headers['cache-control'] == 'no-store'
        for path in ('register', 'login', 'verify-email', 'verify-email/request',
                     'password-reset/request', 'password-reset/confirm'):
            assert client.post('/v1/auth/' + path).status_code == 404
        assert client.get('/health/ready').json() == {'status': 'ok', 'stage': 'foundation'}
