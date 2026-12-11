"""Application settings.

Every value the app needs from the outside world (database URL, Redis URL,
environment name) is read here, ONCE, from environment variables or a `.env`
file. The rest of the code imports `settings` instead of calling `os.getenv`
all over the place. This is the "12-factor app" config rule: config lives in
the environment, never in code, so the same Docker image runs locally, in CI
and in production with different settings.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEV_JWT_SECRET = "dev-only-secret-change-me-in-production-0123456789"  # noqa: S105
# repo_root/models/returnguard_model.joblib, where ml/ saves the trained model.
DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[3] / "models" / "returnguard_model.joblib"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ReturnGuard API"
    environment: Literal["local", "test", "staging", "production"] = "local"
    log_level: str = "INFO"
    # Which git commit is running. Render sets RENDER_GIT_COMMIT by itself; the deploy
    # workflow's smoke test waits until /health shows the commit it just deployed.
    git_commit: str | None = Field(
        default=None, validation_alias=AliasChoices("GIT_COMMIT", "RENDER_GIT_COMMIT")
    )

    # `postgresql+psycopg` tells SQLAlchemy to use the psycopg 3 driver.
    database_url: str = Field(
        default="postgresql+psycopg://returnguard:returnguard@localhost:5432/returnguard"
    )
    redis_url: str = "redis://localhost:6379/0"

    # Frontend origins allowed to call the API (CORS). Either a JSON list
    # '["https://a.com"]' or plain comma-separated text 'https://a.com,https://b.com'.
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
    # Optional pattern for extra origins, e.g. Vercel preview links of one project:
    # https://returnguard-[a-z0-9-]+\.vercel\.app
    cors_origin_regex: str | None = None

    # ---------- Live demo (Phase 5) ----------
    # Allows `create_user --demo` (the public demo logins) outside local/test.
    demo_mode: bool = False
    # A .tar.gz of the models/ folder (a GitHub Release asset). If set and the model
    # file is missing at startup, the API downloads it once. Hosting disks are empty
    # on every start, and the model is too big to keep in git.
    model_bundle_url: str | None = None
    # The dashboard's "Run retraining" button starts this GitHub Actions workflow.
    # Needs a fine-grained token with "Actions: read and write" on the repo; empty = off.
    github_actions_token: str | None = None
    github_repo: str = "21mohit-dotcom/Return_risk_Analyser"
    retrain_workflow: str = "retrain-live.yml"
    # Not "github_ref": GitHub Actions sets GITHUB_REF itself, which would override it.
    retrain_workflow_ref: str = "main"

    # ---------- Auth (Phase 3) ----------
    # Secret used to sign login tokens (JWT). Anyone who knows it can forge a token,
    # so production must set its own long random value (the check below enforces it).
    jwt_secret: str = DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 8  # one analyst shift
    # Keys for machine callers (the checkout / returns service) of POST /score/return,
    # sent in the X-API-Key header. Empty list = no machine access.
    # Like CORS_ORIGINS: a JSON list or comma-separated text.
    service_api_keys: Annotated[list[str], NoDecode] = []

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

    @field_validator("database_url", mode="after")
    @classmethod
    def _use_psycopg_driver(cls, value: str) -> str:
        """Accept the URL exactly as Neon/Render/Heroku show it.

        They print `postgres://` or `postgresql://`; SQLAlchemy would then look for
        the old psycopg2 driver. We use psycopg 3, so the scheme is rewritten.
        """
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @field_validator("cors_origins", "service_api_keys", mode="before")
    @classmethod
    def _split_list(cls, value: object) -> object:
        """Read a list from '["a", "b"]' or from plain text 'a, b' (easier to paste)."""
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                return json.loads(text)
            return [part.strip() for part in text.split(",") if part.strip()]
        return value

    @field_validator("cors_origins", mode="after")
    @classmethod
    def _no_trailing_slash(cls, value: list[str]) -> list[str]:
        # Browsers send "https://x.vercel.app"; a pasted "https://x.vercel.app/" would never match.
        return [origin.rstrip("/") for origin in value]

    @field_validator(
        "cors_origin_regex",
        "model_bundle_url",
        "metrics_token",
        "github_actions_token",
        mode="before",
    )
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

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
