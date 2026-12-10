"""Monitoring for people: is the API healthy, and is the model seeing new kinds of returns?

Machines (Prometheus, Grafana) read GET /metrics instead; these two endpoints turn
the same facts into plain sentences for the dashboard's "System health" page.
"""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession, Scorer
from app.schemas.monitoring import ApiHealth, DriftReport
from app.services.monitoring import api_health, drift_report

router = APIRouter(prefix="/monitoring", tags=["monitoring"])


@router.get("/api")
def get_api_health(
    db: DbSession,
    scorer: Scorer,
    _: CurrentUser,
    window_minutes: Annotated[int, Query(ge=1, le=60)] = 15,
) -> ApiHealth:
    """Requests, errors, rate-limited requests and response times over the last
    `window_minutes` (this API process, since it started), requests per minute for
    the last hour, and real-time scoring in the last 24 hours (from the database)."""
    return api_health(db, scorer, window_minutes)


@router.get("/drift")
def get_drift(
    db: DbSession,
    _: CurrentUser,
    refresh: Annotated[
        bool, Query(description="Recompute now instead of the 1-minute cache")
    ] = False,
) -> DriftReport:
    """Compares the latest returns with the reference period (PSI of the score and of
    every model input) and says in plain words whether the model needs attention."""
    return drift_report(db, refresh)
