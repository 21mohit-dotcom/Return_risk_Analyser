"""Application settings.

Every value the app needs from the outside world (database URL, Redis URL,
environment name) is read here, ONCE, from environment variables or a `.env`
file. The rest of the code imports `settings` instead of calling `os.getenv`
all over the place. This is the "12-factor app" config rule: config lives in
the environment, never in code, so the same Docker image runs locally, in CI
and in production with different settings.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_JWT_SECRET = "dev-only-secret-change-me-in-production-0123456789"  # noqa: S105
# repo_root/models/returnguard_model.joblib, where ml/ saves the trained model.
DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[3] / "models" / "returnguard_model.joblib"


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

    # ---------- Auth (Phase 3) ----------
    # Secret used to sign login tokens (JWT). Anyone who knows it can forge a token,
    # so production must set its own long random value (the check below enforces it).
    jwt_secret: str = DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 8  # one analyst shift
    # Keys for machine callers (the checkout / returns service) of POST /score/return,
    # sent in the X-API-Key header. Empty list = no machine access.
    service_api_keys: list[str] = []

    # ---------- Scoring (Phase 3) ----------
    # The file `make train` writes. If it is missing, the API still works and scores
    # with the rule baseline instead (and says so in every response).
    model_path: Path = DEFAULT_MODEL_PATH
    # Every model from the training race, for side-by-side comparison (never decides).
    # Empty means: the "compare" folder next to model_path.
    compare_dir: Path | None = None
    # Curves, tuning history and experiments from training, for the dashboard's model
    # selection page. Empty means: evaluation_report.json next to model_path.
    report_path: Path | None = None
    # Model scores at or above `threshold` (chosen in training to cost the least R$)
    # are held for review. Scores at or above threshold * this ratio get a medium band.
    medium_band_ratio: float = 0.5
    # How long a customer's history stays in Redis before it is read from Postgres again.
    feature_cache_seconds: int = 600

    @model_validator(mode="after")
    def _no_dev_secret_in_production(self) -> Self:
        if self.environment in {"staging", "production"} and self.jwt_secret == DEV_JWT_SECRET:
            raise ValueError("Set JWT_SECRET to a long random value outside local/test.")
        return self


@lru_cache
def get_settings() -> Settings:
    """Build settings once and reuse them (lru_cache makes this a singleton)."""
    return Settings()


settings = get_settings()
