"""Analyst review queue and decisions."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas.common import Page
from app.schemas.review import DecisionIn, LabelRow, QueueCounts, ReviewCaseOut
from app.schemas.score import Reason
from app.services.review import (
    CaseStatus,
    QueueFilters,
    QueueSort,
    decide,
    decided_labels,
    get_case,
    queue_counts,
    review_queue,
)

router = APIRouter(tags=["review"])


def queue_filters(
    status: CaseStatus = "open",
    category: str | None = None,
    reason: Reason | None = None,
    min_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    max_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    requested_from: date | None = None,
    requested_to: Annotated[date | None, Query(description="Inclusive")] = None,
    q: Annotated[
        str | None, Query(max_length=100, description="Customer name contains, or customer id")
    ] = None,
) -> QueueFilters:
    """The queue's filters, shared by the list and the counts endpoints."""
    return QueueFilters(
        status=status,
        category=category,
        reason=reason,
        min_score=min_score,
        max_score=max_score,
        requested_from=requested_from,
        requested_to=requested_to,
        q=q,
    )


Filters = Annotated[QueueFilters, Depends(queue_filters)]


@router.get("/review-queue")
def get_review_queue(
    db: DbSession,
    _: CurrentUser,
    filters: Filters,
    sort: QueueSort = "-score",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> Page[ReviewCaseOut]:
    """Held returns, riskiest first by default."""
    items, total = review_queue(db, filters, sort=sort, page=page, size=size)
    return Page(items=items, total=total, page=page, size=size)


@router.get("/review-queue/counts")
def get_review_queue_counts(db: DbSession, _: CurrentUser, filters: Filters) -> QueueCounts:
    """How the matching cases split by category, stated reason and score range, so the
    dashboard can show clickable counts instead of making analysts page through."""
    return queue_counts(db, filters)


@router.get("/review-cases/labels")
def get_labels(db: DbSession, _: CurrentUser, since: datetime | None = None) -> list[LabelRow]:
    """Every analyst verdict as a training label (fraud = true), for export.
    app/jobs/retrain.py trains on the same verdicts."""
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
