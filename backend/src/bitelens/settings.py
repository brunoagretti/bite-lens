"""Runtime configuration, read from environment variables prefixed with BITELENS_."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_DATABASE_URL = "postgresql+psycopg://bitelens:bitelens@localhost:5432/bitelens"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BITELENS_")

    # Defaults to the local Compose database. Deployed environments always set it.
    database_url: str = LOCAL_DATABASE_URL


@lru_cache
def get_settings() -> Settings:
    return Settings()
