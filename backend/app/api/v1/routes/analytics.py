"""Overview numbers and charts."""

from datetime import date

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas.analytics import CategoryStat, Summary, TrendPoint
from app.services import analytics

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/summary")
def get_summary(db: DbSession, _: CurrentUser) -> Summary:
    return analytics.summary(db)


@router.get("/trends")
def get_trends(
    db: DbSession,
    _: CurrentUser,
    granularity: analytics.Granularity = "week",
    start: date | None = None,
    end: date | None = None,
) -> list[TrendPoint]:
    """Returns per day, week or month, with how many were high risk."""
    return analytics.trends(db, granularity, start, end)


@router.get("/categories")
def get_categories(db: DbSession, _: CurrentUser) -> list[CategoryStat]:
    return analytics.categories(db)
