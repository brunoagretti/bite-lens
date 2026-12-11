"""Runtime configuration, read from environment variables prefixed with BITELENS_."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_DATABASE_URL = "postgresql+psycopg://bitelens:bitelens@localhost:5432/bitelens"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BITELENS_")

    # Defaults to the local Compose database. Deployed environments always set it.
    database_url: str = LOCAL_DATABASE_URL
    environment: Literal["production", "development", "test"] = "production"
    allowed_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    )
    session_ttl_seconds: int = Field(default=86400, gt=0)
    # Handle of the development account the local MCP server acts for (BITELENS_MCP_ACCOUNT).
    mcp_account: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_-]{0,39}$")

    @property
    def dev_sign_in(self) -> bool:
        return self.environment in {"development", "test"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
