"""Payment Portal browser handoff and server-side code exchange."""

from dataclasses import replace
from datetime import datetime, UTC
from math import ceil
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..auth.crypto import TOKEN_PATTERN, browser_cookie, cookie_name, cookie_options, renewed_browser_cookie, scoped_session_cookies
from ..auth.errors import AuthError
from ..contracts import resources as r
from ..contracts.openapi import ERRORS
from .errors import ErrorEnvelope
from ..integrations.anytoolai.client import PortalCodeInvalid, PortalExpired, PortalRevoked, PortalUnavailable
from ..metrics.identity import record_visitor_milestone, visitor_context
from .auth import metadata
from .dependencies import client_ip, required_runtime, request_browser, validate_bootstrap


router = APIRouter(
    dependencies=[Depends(required_runtime)],
    responses={status: {"model": ErrorEnvelope, "description": code} for status, code in ERRORS.items()},
)


def portal_runtime(request):
    runtime = required_runtime(request)
    if runtime.portal is None or runtime.portal_sessions is None:
        raise AuthError("service_unavailable")
    return runtime


@router.get("/v1/auth/config", response_model=r.AuthConfig, operation_id="getAuthConfig", openapi_extra=metadata("public"))
def auth_config(request: Request):
    return r.AuthConfig(guestEnabled=request.app.state.settings.guest_enabled)


@router.post("/v1/auth/portal/start", response_model=r.PortalStartResource, operation_id="startPortalAuth", openapi_extra=metadata("public", csrf=True, origin=True))
def start(body: r.PortalStartRequest, request: Request):
    validate_bootstrap(request)
    runtime = portal_runtime(request)
    runtime.limiter.enforce("bootstrap", {"ip": client_ip(request)})
    runtime.portal_sessions.cleanup()
    name = browser_cookie(runtime.settings)
    browser = request_browser(request, runtime)
    fresh_browser = None if TOKEN_PATTERN.fullmatch(browser) else runtime.crypto.new_token()
    visitor = visitor_context(request)
    binding = fresh_browser or browser
    attempt = runtime.portal_sessions.begin(binding, body.return_path, visitor)
    response = JSONResponse(r.PortalStartResource(
        authorizeUrl=runtime.portal.begin(attempt.state, attempt.challenge)
    ).model_dump())
    if fresh_browser is not None:
        response.set_cookie(name, fresh_browser, max_age=86400, **cookie_options(runtime.settings))
    # Renew in a binding-specific slot. Delayed responses cannot rewrite a
    # different browser's fixed binding or extend the renewal beyond this start.
    response.set_cookie(renewed_browser_cookie(runtime.settings, attempt.state),
                        runtime.portal_sessions.renew_browser(binding, attempt.binding_deadline),
                        expires=datetime.fromtimestamp(ceil(attempt.binding_deadline.timestamp()), UTC),
                        **cookie_options(runtime.settings))
    locale = "ru" if parse_qs(urlsplit(body.return_path).query).get("entryLocale") == ["ru"] else "en"
    record_visitor_milestone(request, visitor, "registration_handoff", locale)
    return response


@router.post("/v1/auth/portal/exchange", response_model=r.PortalExchangeResource, operation_id="exchangePortalCode", openapi_extra=metadata("public", csrf=True, origin=True))
def exchange(body: r.PortalExchangeRequest, request: Request):
    validate_bootstrap(request)
    runtime = portal_runtime(request)
    runtime.limiter.enforce("bootstrap", {"ip": client_ip(request)})
    attempt = runtime.portal_sessions.consume(request_browser(request, runtime), body.state)
    visitor = (replace(attempt.visitor, received_at=runtime.clock())
               if attempt.visitor is not None else visitor_context(request))
    try:
        delegated = runtime.portal.exchange(body.code, attempt.verifier)
        token = delegated.access_token.get_secret_value()
        verified = runtime.portal.introspect(token, delegated.user_id)
    except PortalCodeInvalid:
        raise AuthError("invalid_token") from None
    except PortalExpired:
        raise AuthError("portal_expired") from None
    except PortalRevoked:
        raise AuthError("portal_revoked") from None
    except PortalUnavailable as error:
        raise AuthError("service_unavailable", retry_after=error.retry_after) from None
    if verified.scope != delegated.scope or verified.user_id != delegated.user_id:
        raise AuthError("service_unavailable")
    revision = verified.consumer_policy_revision
    accepted = runtime.portal_sessions.observe_revision(verified.scope, verified.user_id, revision)
    if not accepted or revision < delegated.consumer_policy_revision:
        raise AuthError("service_unavailable")
    issued = runtime.portal_sessions.install(
        attempt, verified.scope, verified.user_id, token,
        min(delegated.expires_at, verified.valid_until), revision,
    )
    runtime.identity.auth(visitor, issued, "registered" if issued.new_account else "login")
    response = JSONResponse(r.PortalExchangeResource(returnPath=attempt.return_path).model_dump())
    ttl = max(0, ceil((issued.expires_at - runtime.clock()).total_seconds()))
    # Each response writes its own cookie. It can only remove session names
    # already present when its request was sent, never a later exchange's name.
    session_id = issued.principal.session_id
    response.set_cookie(cookie_name(runtime.settings, session_id=session_id), issued.token,
                        max_age=ttl, **cookie_options(runtime.settings))
    for older_id in scoped_session_cookies(runtime.settings, request.cookies):
        if older_id != session_id:
            response.delete_cookie(cookie_name(runtime.settings, session_id=older_id), **cookie_options(runtime.settings))
    if cookie_name(runtime.settings) in request.cookies:
        response.delete_cookie(cookie_name(runtime.settings), **cookie_options(runtime.settings))
    return response
