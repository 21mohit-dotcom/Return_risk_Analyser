"""Overview numbers and charts."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas.analytics import (
    CategoryReasonCell,
    CategoryStat,
    GroupStat,
    ScoreBucket,
    Summary,
    TrendPoint,
)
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
    category: Annotated[str | None, Query(description="Only this category group")] = None,
) -> list[TrendPoint]:
    """Returns per day, week or month, with how many were high risk."""
    return analytics.trends(db, granularity, start, end, category)


@router.get("/categories")
def get_categories(db: DbSession, _: CurrentUser) -> list[CategoryStat]:
    return analytics.categories(db)


@router.get("/reasons")
def get_reasons(db: DbSession, _: CurrentUser) -> list[GroupStat]:
    """Returns by the reason the customer picked, with the high-risk share of each."""
    return analytics.reasons(db)


@router.get("/return-speed")
def get_return_speed(db: DbSession, _: CurrentUser) -> list[GroupStat]:
    """Returns by days between delivery and the request: do fast returns carry more risk?"""
    return analytics.return_speed(db)


@router.get("/score-distribution")
def get_score_distribution(db: DbSession, _: CurrentUser) -> list[ScoreBucket]:
    """How the latest scores spread from 0 to 100, in ten buckets."""
    return analytics.score_distribution(db)


@router.get("/category-reasons")
def get_category_reasons(db: DbSession, _: CurrentUser) -> list[CategoryReasonCell]:
    """High-risk share for every category and stated reason pair (for a heatmap)."""
    return analytics.category_reasons(db)
