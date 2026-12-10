import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from bitelens.db import Base

pytestmark = pytest.mark.db


def test_ready_reports_ok_with_database(db_client: TestClient) -> None:
    response = db_client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_migrations_enable_pgvector(migrated_engine: Engine) -> None:
    with migrated_engine.connect() as connection:
        version = connection.scalar(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        )

    assert version is not None


def test_models_match_migrations(migrated_engine: Engine) -> None:
    with migrated_engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)

    assert diff == [], "models and migrations differ: run `alembic revision --autogenerate`"


def test_migrations_downgrade_and_upgrade_again(
    alembic_cfg: Config, migrated_engine: Engine
) -> None:
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")

    with migrated_engine.connect() as connection:
        revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
    assert revision == ScriptDirectory.from_config(alembic_cfg).get_current_head()
