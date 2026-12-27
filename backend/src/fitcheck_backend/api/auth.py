import hmac

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from ..contracts import resources as r
from ..contracts.openapi import ERRORS, SECURITY
from .errors import ErrorEnvelope
from .dependencies import required_runtime, account_principal, account_session, web_principal, client_ip, validate_web_origin, validate_bootstrap, validate_account_mutation
from ..auth.crypto import TOKEN_PATTERN, browser_cookie, cookie_name, cookie_options, scoped_session_cookies
from ..auth.errors import AuthError

router = APIRouter(dependencies=[Depends(required_runtime)], responses={status: {'model': ErrorEnvelope, 'description': code} for status, code in ERRORS.items()})


def metadata(access, *, csrf=False, origin=False):
    value = {'x-fitcheck-owner-task': 'ANY-645', 'x-fitcheck-implementation': 'implemented', 'security': SECURITY[access]}
    if origin:
        value['parameters'] = [{'name':'Origin','in':'header','required':True,'schema':{'type':'string'}}]
    if csrf:
        value.setdefault('parameters', []).append({'name':'X-CSRF-Token','in':'header','required':access!='account','schema':{'type':'string'}})
        value['x-fitcheck-cookie-mutation'] = {'originRequired': True, 'csrfHeader': 'X-CSRF-Token'}
    return value


def user_resource(principal):
    return r.UserResource(id=str(principal.user_id), email=principal.email, emailVerified=principal.email_verified)


@router.get('/v1/auth/csrf', response_model=r.CsrfResource, operation_id='getAuthCsrf', openapi_extra=metadata('public', origin=True))
def bootstrap(request: Request, logout: bool = False):
    validate_web_origin(request)
    runtime = required_runtime(request)
    runtime.limiter.enforce('bootstrap', {'ip': client_ip(request)})
    if logout:
        scoped = scoped_session_cookies(runtime.settings, request.cookies)
        binding = request.cookies.get(browser_cookie(runtime.settings), "")
        current = runtime.portal_sessions.select_cookie(binding, scoped) if scoped and runtime.portal_sessions else None
        raw = current or next(iter(scoped.values()), request.cookies.get(cookie_name(runtime.settings), ''))
        if TOKEN_PATTERN.fullmatch(raw):
            return r.CsrfResource(csrfToken=runtime.crypto.session_csrf(raw))

    cookie, csrf = runtime.crypto.issue_bootstrap()
    response = JSONResponse(r.CsrfResource(csrfToken=csrf).model_dump(by_alias=True))
    response.set_cookie(cookie_name(runtime.settings, bootstrap=True), cookie, max_age=900, **cookie_options(runtime.settings))
    return response


@router.get('/v1/auth/session', response_model=r.SessionResource, operation_id='getAuthSession', openapi_extra=metadata('web'))
def session(request: Request, principal=Depends(web_principal)):
    issued = account_session(request)
    return r.SessionResource(user=user_resource(issued.principal), csrfToken=issued.csrf_token)


@router.get('/v1/me', response_model=r.UserResource, operation_id='getMe', openapi_extra=metadata('account'))
def me(principal=Depends(account_principal)):
    return user_resource(principal)


@router.post('/v1/auth/logout', status_code=204, operation_id='logout', openapi_extra=metadata('web', csrf=True, origin=True))
def logout(request: Request):
    validate_web_origin(request)
    runtime = required_runtime(request)
    settings = runtime.settings
    browser = request.cookies.get(browser_cookie(settings), '')
    scoped = scoped_session_cookies(settings, request.cookies)
    legacy = request.cookies.get(cookie_name(settings), '')
    candidates = [raw for raw in (*scoped.values(), legacy) if TOKEN_PATTERN.fullmatch(raw)]
    raw = ''
    if candidates:
        tokens = request.headers.getlist('x-csrf-token')
        if len(tokens) == 1 and TOKEN_PATTERN.fullmatch(tokens[0]):
            raw = next((value for value in candidates
                        if hmac.compare_digest(runtime.crypto.session_csrf(value), tokens[0])), '')
        if not raw:
            raise AuthError('forbidden')
    else:
        validate_bootstrap(request)
    if runtime.portal_sessions is not None:
        runtime.portal_sessions.logout(browser, raw)
    # A delayed response must never delete a cookie installed by a newer login.
    return Response(status_code=204)


@router.delete('/v1/me', status_code=204, operation_id='deleteMe', openapi_extra=metadata('account', csrf=True, origin=True))
def delete_me(body: r.PortalDeletionConfirmation, request: Request, principal=Depends(account_principal)):
    validate_account_mutation(request, principal)
    runtime = required_runtime(request)
    runtime.deletion.delete_portal(principal)
    runtime.portal_sessions.logout(request.cookies.get(browser_cookie(runtime.settings), ''))
    return Response(status_code=204)
