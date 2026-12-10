"""Health checks.

Two endpoints, because hosting platforms ask two different questions:

- Liveness  (`/health`):       "Is the process running?" If not, restart it.
  Must NOT touch the database: a slow DB should not get a healthy API killed.
- Readiness (`/health/ready`): "Can it serve real traffic?" Checks Postgres
  and Redis. Returns 503 if either is down so a load balancer stops sending
  requests until they recover.
"""

from typing import Annotated, Literal

import redis
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import Scorer
from app.core.config import settings
from app.db.session import get_db

router = APIRouter(tags=["health"])

CheckStatus = Literal["ok", "error"]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    environment: str
    # Git commit of the running code, when the host tells us (Render does).
    commit: str | None = None


class ReadinessResponse(BaseModel):
    status: CheckStatus
    database: CheckStatus
    redis: CheckStatus
    # Not part of "ready": with no model the API still scores, with the rule fallback.
    scorer: Literal["model", "rules"]
    model_version: str


@router.get("/health")
def liveness() -> HealthResponse:
    return HealthResponse(status="ok", environment=settings.environment, commit=settings.git_commit)


def _check_redis() -> CheckStatus:
    try:
        client = redis.Redis.from_url(
            settings.redis_url, socket_connect_timeout=1, retry=Retry(NoBackoff(), 0)
        )
        client.ping()
    except redis.RedisError:
        return "error"
    return "ok"


def _check_database(db: Session) -> CheckStatus:
    try:
        db.execute(text("SELECT 1"))
    except Exception:  # any driver/connection error means "not ready"
        return "error"
    return "ok"


@router.get("/health/ready")
def readiness(
    response: Response, db: Annotated[Session, Depends(get_db)], scorer: Scorer
) -> ReadinessResponse:
    database = _check_database(db)
    cache = _check_redis()
    overall: CheckStatus = "ok" if database == cache == "ok" else "error"
    if overall == "error":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status=overall,
        database=database,
        redis=cache,
        scorer="model" if scorer.model_loaded else "rules",
        model_version=scorer.version,
    )
