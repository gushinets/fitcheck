from uuid import UUID

STATUS = {
    'session_changed': 409, 'portal_expired': 401, 'portal_revoked': 401, 'invalid_credentials': 401, 'unauthenticated': 401, 'invalid_token': 400,
    'forbidden': 403, 'email_not_verified': 403, 'registration_conflict': 409,
    'ownership_conflict': 409, 'email_unavailable': 503, 'service_unavailable': 503,
    'rate_limited': 429, 'not_found': 404,
}


class AuthError(Exception):
    def __init__(self, code: str, *, retry_after: int | None = None, revoked_account_id: UUID | None = None,
                 logout_account_id: UUID | None = None):
        super().__init__(code)
        self.code = code
        self.status = STATUS[code]
        self.retry_after = retry_after
        self.revoked_account_id = revoked_account_id
        self.logout_account_id = logout_account_id
        self.logout_digest: str | None = None
