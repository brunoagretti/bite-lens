from secrets import token_urlsafe

from fastapi import APIRouter, Request, Response

from bitelens.accounts import service
from bitelens.accounts.schemas import CsrfView, DevLogin, SessionView
from bitelens.api.dependencies import (
    LOCAL_SESSION_COOKIE,
    SESSION_COOKIE,
    AuditRoute,
    CsrfHeader,
    Db,
    Identity,
    MutationIdentity,
    RuntimeSettings,
    browser_token,
    local_http,
    require_csrf,
    require_origin,
)
from bitelens.api.errors import documented_errors

router = APIRouter(prefix="/auth", tags=["auth"])
dev_router = APIRouter(prefix="/auth", tags=["development auth"])
DEV_CSRF_COOKIE = "__Host-bitelens_login"
LOCAL_CSRF_COOKIE = "bitelens_dev_login"


def _session_cookie_name(secure: bool) -> str:
    return SESSION_COOKIE if secure else LOCAL_SESSION_COOKIE


def _login_cookie_name(secure: bool) -> str:
    return DEV_CSRF_COOKIE if secure else LOCAL_CSRF_COOKIE


@dev_router.get("/csrf")
def issue_login_csrf(request: Request, response: Response, settings: RuntimeSettings) -> CsrfView:
    secure = not local_http(request, settings)
    token = token_urlsafe(32)
    response.set_cookie(
        _login_cookie_name(secure),
        token,
        secure=secure,
        httponly=True,
        samesite="strict",
        max_age=600,
        path="/",
    )
    return CsrfView(csrf_token=service.csrf_for(token, "dev-login"))


@dev_router.post("/dev-login", responses=documented_errors(401, 403, 422))
def dev_login(
    data: DevLogin,
    request: Request,
    response: Response,
    db: Db,
    settings: RuntimeSettings,
    csrf: CsrfHeader,
    route: AuditRoute,
) -> SessionView:
    require_origin(request, settings)
    secure = not local_http(request, settings)
    login_cookie = _login_cookie_name(secure)
    bootstrap = request.cookies.get(login_cookie)
    require_csrf(csrf, service.csrf_for(bootstrap, "dev-login") if bootstrap else None)
    previous = browser_token(request, settings, request.cookies.get(SESSION_COOKIE))
    token, identity = service.dev_login(
        db,
        data.handle,
        settings.session_ttl_seconds,
        previous_token=previous,
        route=route,
    )
    response.set_cookie(
        _session_cookie_name(secure),
        token,
        secure=secure,
        httponly=True,
        samesite="lax",
        max_age=settings.session_ttl_seconds,
        path="/",
    )
    response.delete_cookie(login_cookie, secure=secure, httponly=True, samesite="strict", path="/")
    return SessionView(user=identity.user, csrf_token=identity.csrf_token)


@router.get("/session", responses=documented_errors(401))
def session(identity: Identity) -> SessionView:
    return SessionView(user=identity.user, csrf_token=identity.csrf_token)


@router.post("/logout", status_code=204, responses=documented_errors(401, 403))
def logout(
    request: Request,
    response: Response,
    db: Db,
    identity: MutationIdentity,
    settings: RuntimeSettings,
    route: AuditRoute,
) -> None:
    service.logout(db, identity, route=route)
    secure = not local_http(request, settings)
    response.delete_cookie(
        _session_cookie_name(secure),
        secure=secure,
        httponly=True,
        samesite="lax",
        path="/",
    )
