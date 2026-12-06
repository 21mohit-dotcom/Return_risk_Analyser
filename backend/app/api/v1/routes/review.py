"""Analyst review queue and decisions."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas.common import Page
from app.schemas.review import DecisionIn, LabelRow, ReviewCaseOut
from app.services.review import (
    CaseStatus,
    QueueSort,
    decide,
    decided_labels,
    get_case,
    review_queue,
)

router = APIRouter(tags=["review"])


@router.get("/review-queue")
def get_review_queue(
    db: DbSession,
    _: CurrentUser,
    status: CaseStatus = "open",
    category: str | None = None,
    min_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    sort: QueueSort = "-score",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> Page[ReviewCaseOut]:
    """Held returns, riskiest first by default."""
    items, total = review_queue(
        db,
        status=status,
        category=category,
        min_score=min_score,
        sort=sort,
        page=page,
        size=size,
    )
    return Page(items=items, total=total, page=page, size=size)


@router.get("/review-cases/labels")
def get_labels(db: DbSession, _: CurrentUser, since: datetime | None = None) -> list[LabelRow]:
    """Every analyst verdict as a training label (fraud = true). Phase 6 retraining
    reads this to learn from real decisions."""
    return decided_labels(db, since)


@router.get("/review-cases/{case_id}", responses={404: {"description": "Case not found"}})
def get_review_case(case_id: int, db: DbSession, _: CurrentUser) -> ReviewCaseOut:
    return get_case(db, case_id)


@router.post(
    "/review-cases/{case_id}/decision",
    responses={404: {"description": "Case not found"}, 409: {"description": "Already decided"}},
)
def post_decision(
    case_id: int, body: DecisionIn, db: DbSession, user: CurrentUser
) -> ReviewCaseOut:
    """Record the analyst's verdict. fraud rejects the refund, legit approves it."""
    return decide(db, case_id, user, body.decision, body.notes)
