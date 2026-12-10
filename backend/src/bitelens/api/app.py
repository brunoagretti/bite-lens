"""FastAPI application factory. Run with `uvicorn --factory bitelens.api.app:create_app`."""

from fastapi import FastAPI

from bitelens.api import health


def create_app() -> FastAPI:
    app = FastAPI(title="Bite Lens API", version="0.1.0")
    app.include_router(health.router)
    return app
