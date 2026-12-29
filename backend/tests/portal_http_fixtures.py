"""Isolated delegated authority for product HTTP tests that seed local sessions."""
from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5

from fitcheck_backend.auth.crypto import AuthCrypto
from fitcheck_backend.integrations.anytoolai.client import PortalCodeInvalid, PortalRevoked
from fitcheck_backend.integrations.anytoolai.contracts import PortalExchange, PortalIntrospection, PortalScope


SETTINGS = dict(
    portal_api_url="https://api.portal.invalid", portal_authorize_url="https://portal.invalid/en/backend/authorize",
    portal_consumer_id="fitcheck", portal_tenant_id="test", portal_region="eu",
    portal_service_key="fixture", portal_credential_key="bb" * 32, portal_credential_key_id="fixture",
)


class SeededPortal:
    def __init__(self, runtime):
        self.runtime = runtime
        self.scope = PortalScope("fitcheck", "test", "eu")
        self.tokens = {}
        self.browsers = {}
        self.codes = {}
        self.failure = None

    def issue(self, name):
        sessions = self.runtime.portal_sessions
        owner = uuid5(NAMESPACE_URL, "fitcheck-test:" + name)
        browser, token = AuthCrypto.new_token(), AuthCrypto.new_token()
        attempt = sessions.consume(browser, sessions.begin(browser, "/").state)
        deadline = self.runtime.clock() + timedelta(minutes=10)
        issued = sessions.install(attempt, self.scope, owner, token, deadline, revision=1)
        self.tokens[token] = (owner, deadline)
        self.browsers[issued.token] = browser
        return issued

    def introspect(self, token, expected_user):
        value = self.tokens.get(token)
        if value is None or value[0] != expected_user:
            raise PortalRevoked()
        owner, deadline = value
        return PortalIntrospection.model_validate(dict(
            schema_version=2, consumer_id=self.scope.consumer_id, tenant_id=self.scope.tenant_id,
            region=self.scope.region, user_id=str(owner), consumer_policy_revision=1,
            valid_until=deadline.isoformat(),
        ))

    def logout(self, issued):
        self.runtime.portal_sessions.logout(self.browsers[issued.token], issued.token)

    def begin(self, state, challenge):
        return self.runtime.settings.make_portal_client().begin(state, challenge)

    def stage(self, name):
        code = AuthCrypto.new_token()
        self.codes[code] = uuid5(NAMESPACE_URL, "fitcheck-test:" + name)
        return code

    def exchange(self, code, verifier):
        if self.failure:
            raise self.failure()
        owner = self.codes.pop(code, None)
        if owner is None:
            raise PortalCodeInvalid()
        token = AuthCrypto.new_token()
        deadline = self.runtime.clock() + timedelta(minutes=10)
        self.tokens[token] = (owner, deadline)
        response = self.introspect(token, owner).model_dump()
        response["expires_at"] = response.pop("valid_until").isoformat()
        response["user_id"] = str(response["user_id"])
        return PortalExchange.model_validate(response | {"access_token": token, "token_type": "Bearer"})
