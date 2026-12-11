"""HTTP session resolution and mutation guards."""

from collections.abc import Iterator
from hmac import compare_digest
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, Header, Request, Security
from fastapi.security import APIKeyCookie
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from bitelens.accounts import service
from bitelens.accounts.schemas import AccountView
from bitelens.db import get_engine
from bitelens.errors import DomainError, ErrorCode
from bitelens.settings import Settings

API_PREFIX = "/api/v1"
SESSION_COOKIE = "__Host-bitelens_session"
LOCAL_SESSION_COOKIE = "bitelens_dev_session"
CSRF_HEADER = "X-CSRF-Token"
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
session_cookie = APIKeyCookie(name=SESSION_COOKIE, auto_error=False, scheme_name="BrowserSession")


def get_db(engine: Annotated[Engine, Depends(get_engine)]) -> Iterator[Session]:
    with Session(engine) as db:
        yield db


def app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


type Db = Annotated[Session, Depends(get_db)]
type RuntimeSettings = Annotated[Settings, Depends(app_settings)]
type CsrfHeader = Annotated[str, Header(alias=CSRF_HEADER)]


def local_http(request: Request, settings: Settings) -> bool:
    return (
        settings.dev_sign_in
        and request.url.scheme == "http"
        and request.url.hostname in LOOPBACK_HOSTS
    )


def browser_token(request: Request, settings: Settings, secure_token: str | None) -> str | None:
    name = LOCAL_SESSION_COOKIE if local_http(request, settings) else SESSION_COOKIE
    return request.cookies.get(name) if name == LOCAL_SESSION_COOKIE else secure_token


def require_origin(request: Request, settings: Settings) -> None:
    origins = request.headers.getlist("origin")
    if len(origins) == 1 and origins[0] in settings.allowed_origins:
        origin = urlsplit(origins[0])
        if origin.scheme == "https" or (
            origin.scheme == "http"
            and origin.hostname in LOOPBACK_HOSTS
            and local_http(request, settings)
        ):
            return
    raise DomainError(ErrorCode.CSRF_REJECTED, "Request origin is not allowed")


def require_csrf(actual: str, expected: str | None) -> None:
    if expected is None or not compare_digest(actual.encode(), expected.encode()):
        raise DomainError(ErrorCode.CSRF_REJECTED, "CSRF token is missing or invalid")


def browser_identity(
    request: Request,
    db: Db,
    settings: RuntimeSettings,
    secure_token: Annotated[str | None, Security(session_cookie)],
) -> service.BrowserIdentity:
    token = browser_token(request, settings, secure_token)
    if not token:
        raise DomainError(ErrorCode.UNAUTHENTICATED, "Sign in to continue")
    return service.get_session(db, token, allow_dev=settings.dev_sign_in)


type Identity = Annotated[service.BrowserIdentity, Depends(browser_identity)]


def mutation_identity(
    request: Request,
    identity: Identity,
    settings: RuntimeSettings,
    csrf: CsrfHeader,
) -> service.BrowserIdentity:
    require_origin(request, settings)
    require_csrf(csrf, identity.csrf_token)
    return identity


type MutationIdentity = Annotated[service.BrowserIdentity, Depends(mutation_identity)]


def current_account(identity: Identity) -> AccountView:
    return identity.user


def writing_account(identity: MutationIdentity) -> AccountView:
    return identity.user


type Account = Annotated[AccountView, Depends(current_account)]
type Writer = Annotated[AccountView, Depends(writing_account)]


def audit_route(request: Request) -> str:
    return f"{request.method} {request.scope['route'].path}"


type AuditRoute = Annotated[str, Depends(audit_route)]
