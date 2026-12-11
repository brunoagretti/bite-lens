"""Alembic environment. Migrations run synchronously, like the application."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

# Import each model module before reading the registry for autogenerate.
import bitelens.accounts.models
import bitelens.audit.models
import bitelens.equivalences.models
import bitelens.jobs.models
import bitelens.meals.models
import bitelens.plans.models
import bitelens.retrieval.models  # noqa: F401
from bitelens.db import Base
from bitelens.settings import get_settings

config = context.config

if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def database_url() -> str:
    return config.get_main_option("sqlalchemy.url") or get_settings().database_url


def run_migrations_offline() -> None:
    context.configure(
        url=database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
