"""FastAPI application factory. Run with `uvicorn --factory bitelens.api.app:create_app`."""

from collections.abc import Awaitable, Callable
from functools import partial
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from bitelens.api import errors, health
from bitelens.api.routes import (
    auth,
    calendar,
    days,
    equivalences,
    meals,
    plans,
    profile,
    suggestions,
    weeks,
)
from bitelens.db import engine_for_url, get_engine
from bitelens.errors import DomainError
from bitelens.settings import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="Bite Lens API", version="0.1.0")
    runtime = settings or get_settings()
    app.state.settings = runtime
    if settings is not None:
        app.dependency_overrides[get_engine] = partial(engine_for_url, runtime.database_url)
    app.exception_handler(DomainError)(errors.domain_error)
    app.exception_handler(RequestValidationError)(errors.validation_error)
    app.exception_handler(HTTPException)(errors.http_error)
    app.exception_handler(Exception)(errors.unexpected_error)

    @app.middleware("http")
    async def request_metadata(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        if request.url.path.startswith(("/auth/", "/api/")):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.include_router(health.router)
    app.include_router(auth.router)
    if runtime.dev_sign_in:
        app.include_router(auth.dev_router)
    for router in (
        profile.router,
        plans.router,
        calendar.router,
        equivalences.router,
        meals.router,
        days.router,
        weeks.router,
        suggestions.router,
    ):
        app.include_router(router)
    return app
