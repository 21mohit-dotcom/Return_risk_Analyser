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

    # ---------- Rate limiting (Phase 6) ----------
    # Limits are "<count>/<period>", counted per caller in a moving window kept in
    # Redis, so every API container shares the same counts. If Redis is down each
    # container counts in its own memory instead (the API keeps working).
    rate_limit_enabled: bool = True
    rate_limit_storage_uri: str | None = None  # empty = REDIS_URL; "memory://" for no Redis
    # Login, per IP address: slows down password guessing.
    rate_limit_login: str = "10/minute"
    # POST /score/return. The checkout service (X-API-Key) is trusted and busy; a person
    # using the dashboard sandbox needs far less.
    rate_limit_score_service: str = "3000/minute"
    rate_limit_score_user: str = "60/minute"
    # Every other endpoint, per caller and endpoint.
    rate_limit_default: str = "300/minute"

    # ---------- Monitoring (Phase 6) ----------
    # If set, GET /metrics needs "Authorization: Bearer <this token>". Empty = open,
    # fine on a laptop or a private network; set it when the API is on the internet.
    metrics_token: str | None = None
    # Score drift: the first `drift_reference_days` of scored returns are the
    # baseline, compared with the latest `drift_window_days`.
    drift_reference_days: int = 60
    drift_window_days: int = 30
    # Fewer returns than this in either period = "not enough data". PSI over 10 bins has
    # a noise floor of about 9 * (1/n_ref + 1/n_cur): with 200 returns that is ~0.05,
    # safely under the 0.1 "watch" line; with 50 it would be ~0.2 (false alarms).
    drift_min_returns: int = 200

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
