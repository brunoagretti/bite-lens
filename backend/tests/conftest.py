"""Shared fixtures. Database tests run against a throwaway database created per session."""

from collections.abc import Callable, Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, create_engine, make_url, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from bitelens.api.app import create_app
from bitelens.api.dependencies import get_db
from bitelens.db import create_db_engine, get_engine
from bitelens.settings import Settings, get_settings

BACKEND_DIR = Path(__file__).resolve().parents[1]


def alembic_config(url: str) -> Config:
    config = Config(BACKEND_DIR / "alembic.ini")
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    server_url = make_url(get_settings().database_url)
    name = f"bitelens_test_{uuid4().hex[:8]}"
    admin = create_engine(server_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
    except OperationalError as exc:
        admin.dispose()
        pytest.fail(
            "PostgreSQL is not reachable. Start it with `docker compose up -d db` "
            f"or set BITELENS_DATABASE_URL ({type(exc).__name__})",
            pytrace=False,
        )
    try:
        yield server_url.set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(scope="session")
def alembic_cfg(database_url: str) -> Config:
    return alembic_config(database_url)


@pytest.fixture(scope="session")
def migrated_engine(database_url: str, alembic_cfg: Config) -> Iterator[Engine]:
    command.upgrade(alembic_cfg, "head")
    engine = create_db_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def db_connection(migrated_engine: Engine) -> Iterator[Connection]:
    with migrated_engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture
def db_session(db_connection: Connection) -> Iterator[Session]:
    with Session(db_connection, join_transaction_mode="create_savepoint") as db:
        yield db


@pytest.fixture
def make_db_client(
    migrated_engine: Engine,
    db_connection: Connection,
) -> Callable[..., TestClient]:
    def db_override() -> Iterator[Session]:
        with Session(db_connection, join_transaction_mode="create_savepoint") as db:
            yield db

    def new_client(
        *,
        base_url: str = "https://bitelens.test",
        environment: str = "test",
    ) -> TestClient:
        settings = Settings.model_validate(
            {
                "environment": environment,
                "allowed_origins": [base_url],
            }
        )
        app = create_app(settings)
        app.dependency_overrides[get_engine] = lambda: migrated_engine
        app.dependency_overrides[get_db] = db_override
        return TestClient(app, base_url=base_url)

    return new_client


@pytest.fixture
def db_client(make_db_client: Callable[..., TestClient]) -> Iterator[TestClient]:
    with make_db_client() as test_client:
        yield test_client
