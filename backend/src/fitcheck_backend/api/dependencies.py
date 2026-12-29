import hmac
from fastapi import Request
from ..auth.errors import AuthError
from ..auth.crypto import browser_cookie, cookie_name, renewed_browser_cookies, scoped_session_cookies, TOKEN_PATTERN
from ..auth.access import require_verified


def required_runtime(request: Request):
    value = request.app.state.auth_runtime
    if not request.app.state.settings.auth_enabled or value is None:
        raise AuthError('service_unavailable')
    return value


def client_ip(request: Request) -> str:
    return request.client.host if request.client else 'unknown-peer'


def _origin(request: Request) -> str:
    origins = request.headers.getlist('origin')
    if len(origins) != 1 or origins[0] not in request.app.state.settings.allowed_origins:
        raise AuthError('forbidden')
    return origins[0]


def validate_web_origin(request: Request) -> None:
    if not _origin(request).startswith(('https://', 'http://')):
        raise AuthError('forbidden')


def request_browser(request: Request, runtime) -> str:
    settings = runtime.settings
    raw = request.cookies.get(browser_cookie(settings), "")
    if runtime.portal_sessions is None:
        return raw
    renewed = renewed_browser_cookies(settings, request.cookies)
    return runtime.portal_sessions.current_browser(raw, list(renewed.values()))


def account_session(request: Request):
    runtime = required_runtime(request)
    legacy = request.cookies.get(cookie_name(runtime.settings))
    scoped = scoped_session_cookies(runtime.settings, request.cookies)
    if request.headers.getlist("authorization"):
        raise AuthError("forbidden" if scoped or legacy is not None else "unauthenticated")
    if not scoped and legacy is None:
        raise AuthError("unauthenticated")
    issued = getattr(request.state, "portal_session", None)
    if issued is None:
        if runtime.portal is None or runtime.portal_sessions is None:
            raise AuthError("service_unavailable")
        binding = request_browser(request, runtime) if scoped else ""
        cookie = runtime.portal_sessions.select_cookie(binding, scoped) if scoped else legacy
        if cookie is None:
            raise AuthError("unauthenticated")
        try:
            issued = runtime.portal_sessions.resolve(cookie, runtime.portal)
        except AuthError as error:
            if error.logout_account_id is not None and request.url.path == "/v1/auth/session":
                error.logout_digest = runtime.crypto.digest(runtime.crypto.session_csrf(cookie))
            raise
        request.state.portal_session = issued
        request.state.owner_ref = runtime.crypto.subject_digest("log-owner", str(issued.principal.owner_id))[:24]
    proofs = request.headers.getlist("x-csrf-token")
    if request.method == "GET" and request.url.path != "/v1/auth/session" and proofs:
        if len(proofs) != 1 or not TOKEN_PATTERN.fullmatch(proofs[0]) or not hmac.compare_digest(
            proofs[0], issued.csrf_token
        ):
            raise AuthError("session_changed")
    return issued


def account_principal(request: Request):
    return account_session(request).principal


def web_principal(request: Request):
    principal = account_principal(request)
    if principal.kind != 'web':
        raise AuthError('forbidden')
    return principal


def verified_principal(request: Request):
    return require_verified(account_principal(request))


def validate_session_csrf(request: Request, principal) -> None:
    runtime = required_runtime(request)
    tokens = request.headers.getlist('x-csrf-token')
    if principal.kind != 'web' or len(tokens) != 1 or TOKEN_PATTERN.fullmatch(tokens[0]) is None:
        raise AuthError('forbidden')
    session = account_session(request)
    if session.principal.session_id != principal.session_id or not hmac.compare_digest(tokens[0], session.csrf_token):
        raise AuthError('forbidden')


def validate_bootstrap(request: Request) -> None:
    runtime = required_runtime(request)
    validate_web_origin(request)
    tokens = request.headers.getlist('x-csrf-token')
    cookie = request.cookies.get(cookie_name(runtime.settings, bootstrap=True), '')
    if len(tokens) != 1 or not runtime.crypto.verify_bootstrap(cookie, tokens[0]):
        raise AuthError('forbidden')


def validate_account_mutation(request: Request, principal) -> None:
    validate_web_origin(request)
    validate_session_csrf(request, principal)


from typing import Literal
from ..guests.types import AccessIdentity
from ..guests.sessions import guest_cookie_name


def resolve_identity(request: Request, mode: Literal['account','guest'] | None = None):
    return _resolve_identity(request, mode)


def resolve_job_reader(request: Request, mode: Literal['account','guest'] | None = None):
    # Polling an admitted job is independent of whether new guests are allowed.
    return _resolve_identity(request, mode, allow_existing_guest=True)


def _resolve_identity(request: Request, mode: Literal['account','guest'] | None, *, allow_existing_guest=False):
    runtime=required_runtime(request)
    guest_cookie = request.cookies.get(guest_cookie_name(runtime.settings))
    if mode is None:
        has_account = (
            cookie_name(runtime.settings) in request.cookies
            or bool(scoped_session_cookies(runtime.settings, request.cookies))
        )
        infer_guest = runtime.settings.guest_enabled or (allow_existing_guest and guest_cookie is not None)
        mode = 'guest' if infer_guest and not has_account else 'account'
    if request.headers.getlist('authorization'):
        raise AuthError('forbidden' if request.cookies else 'unauthenticated')
    if mode=='guest':
        if not runtime.settings.guest_enabled and not allow_existing_guest:
            raise AuthError('forbidden')
        identity = runtime.guests.resolve(guest_cookie)
        request.state.owner_ref = runtime.crypto.subject_digest('log-owner', str(identity.owner_id))[:24]
        return identity
    principal=verified_principal(request)
    issued=account_session(request)
    return AccessIdentity('account',principal.owner_id,principal.session_id,issued.expires_at,principal.user_id,principal.portal_revision)


def validate_identity_mutation(request: Request,identity):
    runtime=required_runtime(request)
    validate_web_origin(request)
    if identity.mode=='account':
        validate_session_csrf(request,verified_principal(request))
    else:
        values=request.headers.getlist('x-csrf-token')
        token=request.cookies.get(guest_cookie_name(runtime.settings),'')
        if len(values)!=1 or TOKEN_PATTERN.fullmatch(values[0]) is None or not hmac.compare_digest(values[0],runtime.guests.csrf(token)):
            raise AuthError('forbidden')
