"""Application settings.

Every value the app needs from the outside world (database URL, Redis URL,
environment name) is read here, ONCE, from environment variables or a `.env`
file. The rest of the code imports `settings` instead of calling `os.getenv`
all over the place. This is the "12-factor app" config rule: config lives in
the environment, never in code, so the same Docker image runs locally, in CI
and in production with different settings.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ReturnGuard API"
    environment: Literal["local", "test", "staging", "production"] = "local"
    log_level: str = "INFO"

    # `postgresql+psycopg` tells SQLAlchemy to use the psycopg 3 driver.
    database_url: str = Field(
        default="postgresql+psycopg://returnguard:returnguard@localhost:5432/returnguard"
    )
    redis_url: str = "redis://localhost:6379/0"

    # Comma-separated list of frontend origins allowed to call the API (CORS).
    cors_origins: list[str] = ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    """Build settings once and reuse them (lru_cache makes this a singleton)."""
    return Settings()


settings = get_settings()
