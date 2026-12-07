"""The analyst review queue and decisions (human in the loop).

Every high-risk return opens a review case. An analyst reads the score and reasons,
checks the customer, and decides "fraud" (refuse the refund) or "legit" (approve).
Each decision is also a new, real label: GET /review-cases/labels exports them for
the retraining job (Phase 6), so the model learns from its own mistakes.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any, Literal, cast

from sqlalchemy import Select, case, func, select
from sqlalchemy.orm import Session

from app.models import Customer, OrderItem, Product, Return, ReviewCase, RiskScore, User
from app.schemas.review import LabelRow, QueueCounts, QueueFacet, ReviewCaseOut
from app.services.customer_features import refresh_customer_features
from app.services.errors import ConflictError, NotFoundError
from app.services.scoring import utc_now

CaseStatus = Literal["open", "decided", "all"]
QueueSort = Literal["-score", "created", "-refund", "-requested", "requested"]


@dataclass(frozen=True)
class QueueFilters:
    """Every way the queue can be narrowed down. None means "no filter"."""

    status: CaseStatus = "open"
    category: str | None = None
    reason: str | None = None
    min_score: int | None = None
    max_score: int | None = None
    requested_from: date | None = None
    requested_to: date | None = None  # inclusive
    q: str | None = None  # customer name contains, or the exact customer id


def _filtered(query: Select[Any], f: QueueFilters) -> Select[Any]:
    if f.status != "all":
        query = query.where(ReviewCase.status == f.status)
    if f.category is not None:
        query = query.where(Product.category_group == f.category)
    if f.reason is not None:
        query = query.where(Return.reason == f.reason)
    if f.min_score is not None:
        query = query.where(RiskScore.score >= f.min_score)
    if f.max_score is not None:
        query = query.where(RiskScore.score <= f.max_score)
    if f.requested_from is not None:
        query = query.where(Return.requested_at >= f.requested_from)
    if f.requested_to is not None:
        query = query.where(Return.requested_at < f.requested_to + timedelta(days=1))
    if f.q:
        text = f.q.strip()
        if text.isdigit():
            query = query.where(Return.customer_id == int(text))
        else:
            query = query.where(Customer.name.ilike(f"%{text}%"))
    return query


# What a decision does to the return.
RETURN_STATUS_AFTER = {"fraud": "rejected", "legit": "approved"}


def _cases() -> Select[Any]:
    return cast(
        "Select[Any]",
        select(ReviewCase, RiskScore, Return, Customer.name, Product.category_group)
        .join(RiskScore, RiskScore.id == ReviewCase.risk_score_id)
        .join(Return, Return.id == ReviewCase.return_id)
        .join(Customer, Customer.id == Return.customer_id)
        .join(OrderItem, OrderItem.id == Return.order_item_id)
        .join(Product, Product.id == OrderItem.product_id),
    )


def _out(row: Any) -> ReviewCaseOut:
    case, score, ret, name, group = row
    return ReviewCaseOut(
        id=case.id,
        status=case.status,
        decision=case.decision,
        notes=case.notes,
        analyst_id=case.analyst_id,
        decided_at=case.decided_at,
        created_at=case.created_at,
        return_id=ret.id,
        customer_id=ret.customer_id,
        customer_name=name,
        score=score.score,
        band=score.band,
        reasons=list(score.top_reasons),
        refund_amount=float(ret.refund_amount),
        category_group=group,
        reason=ret.reason,
        reason_text=ret.reason_text,
        requested_at=ret.requested_at,
    )


def review_queue(
    db: Session, filters: QueueFilters, *, sort: QueueSort, page: int, size: int
) -> tuple[list[ReviewCaseOut], int]:
    q = _filtered(_cases(), filters)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    order = {
        "-score": (RiskScore.score.desc(), ReviewCase.id),
        "created": (ReviewCase.created_at, ReviewCase.id),
        "-refund": (Return.refund_amount.desc(), ReviewCase.id),
        "-requested": (Return.requested_at.desc(), ReviewCase.id),
        "requested": (Return.requested_at, ReviewCase.id),
    }[sort]
    rows = db.execute(q.order_by(*order).limit(size).offset((page - 1) * size)).all()
    return [_out(r) for r in rows], total


SCORE_RANGES = [(90, 100, "90-100"), (80, 89, "80-89"), (0, 79, "up to 79")]


def queue_counts(db: Session, filters: QueueFilters) -> QueueCounts:
    """Case counts and refunds per category, reason and score range, for the cases
    matching `filters`. Each split ignores its own filter, so the analyst still sees
    the other options (like the counts next to filters on a shopping site)."""

    def joined(*columns: Any) -> Select[Any]:
        return (
            select(*columns)
            .select_from(ReviewCase)
            .join(RiskScore, RiskScore.id == ReviewCase.risk_score_id)
            .join(Return, Return.id == ReviewCase.return_id)
            .join(Customer, Customer.id == Return.customer_id)
            .join(OrderItem, OrderItem.id == Return.order_item_id)
            .join(Product, Product.id == OrderItem.product_id)
        )

    refund_sum = func.coalesce(func.sum(Return.refund_amount), 0)

    def facet(key: Any, f: QueueFilters) -> list[QueueFacet]:
        q = _filtered(joined(key.label("key"), func.count(), refund_sum), f).group_by(key)
        rows = db.execute(q.order_by(func.count().desc())).all()
        return [QueueFacet(key=str(k), cases=n, refund_amount=float(r)) for k, n, r in rows]

    score_range = case(
        *[(RiskScore.score.between(lo, hi), label) for lo, hi, label in SCORE_RANGES]
    )
    by_score = {
        x.key: x for x in facet(score_range, replace(filters, min_score=None, max_score=None))
    }
    by_category = facet(Product.category_group, replace(filters, category=None))
    cases, refund = db.execute(_filtered(joined(func.count(), refund_sum), filters)).one()
    return QueueCounts(
        cases=cases,
        refund_amount=float(refund),
        by_category=by_category,
        by_reason=facet(Return.reason, replace(filters, reason=None)),
        by_score=[by_score[label] for _, _, label in SCORE_RANGES if label in by_score],
    )


def get_case(db: Session, case_id: int) -> ReviewCaseOut:
    row = db.execute(_cases().where(ReviewCase.id == case_id)).one_or_none()
    if row is None:
        raise NotFoundError(f"Review case {case_id} not found.")
    return _out(row)


def decide(
    db: Session, case_id: int, analyst: User, decision: str, notes: str | None
) -> ReviewCaseOut:
    # FOR UPDATE locks the row until commit, so two analysts clicking at the same
    # moment cannot both decide the same case.
    case = db.scalar(select(ReviewCase).where(ReviewCase.id == case_id).with_for_update())
    if case is None:
        raise NotFoundError(f"Review case {case_id} not found.")
    if case.status == "decided":
        raise ConflictError(f"Case {case_id} was already decided ({case.decision}).")
    case.status = "decided"
    case.decision = decision
    case.notes = notes
    case.analyst_id = analyst.id
    case.decided_at = utc_now()
    ret = db.get(Return, case.return_id)
    assert ret is not None  # noqa: S101 (foreign key guarantees it)
    ret.status = RETURN_STATUS_AFTER[decision]
    db.flush()
    refresh_customer_features(db.connection(), ret.customer_id)
    db.commit()
    return get_case(db, case_id)


def decided_labels(db: Session, since: datetime | None) -> list[LabelRow]:
    q = (
        select(ReviewCase, RiskScore)
        .join(RiskScore, RiskScore.id == ReviewCase.risk_score_id)
        .where(ReviewCase.status == "decided")
        .order_by(ReviewCase.decided_at)
    )
    if since is not None:
        q = q.where(ReviewCase.decided_at >= since)
    return [
        LabelRow(
            return_id=case.return_id,
            is_fraud=case.decision == "fraud",
            decided_at=case.decided_at,
            model_version=score.model_version,
            score=score.score,
        )
        for case, score in db.execute(q).all()
    ]
