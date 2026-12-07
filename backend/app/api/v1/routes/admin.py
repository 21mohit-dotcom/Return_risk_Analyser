"""Admin console: team activity and scorer behaviour. Admins only (403 otherwise)."""

from fastapi import APIRouter

from app.api.deps import AdminUser, DbSession
from app.schemas.admin import Activity, ScoringStats
from app.services import admin

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/activity")
def get_activity(db: DbSession, _: AdminUser) -> Activity:
    """Decisions per user, decisions per day (last 30 days) and the open backlog."""
    return admin.activity(db)


@router.get("/scoring")
def get_scoring_stats(db: DbSession, _: AdminUser) -> ScoringStats:
    """How many scores came from the API, the batch job and the rule fallback, live
    scoring latency (p50 and p95), and which model versions produced them."""
    return admin.scoring_stats(db)
