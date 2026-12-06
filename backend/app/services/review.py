"""The analyst review queue and decisions (human in the loop).

Every high-risk return opens a review case. An analyst reads the score and reasons,
checks the customer, and decides "fraud" (refuse the refund) or "legit" (approve).
Each decision is also a new, real label: GET /review-cases/labels exports them for
the retraining job (Phase 6), so the model learns from its own mistakes.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.models import Customer, OrderItem, Product, Return, ReviewCase, RiskScore, User
from app.schemas.review import LabelRow, ReviewCaseOut
from app.services.customer_features import refresh_customer_features
from app.services.errors import ConflictError, NotFoundError
from app.services.scoring import utc_now

CaseStatus = Literal["open", "decided", "all"]
QueueSort = Literal["-score", "created", "-refund"]

# What a decision does to the return.
RETURN_STATUS_AFTER = {"fraud": "rejected", "legit": "approved"}


def _cases() -> Select[ReviewCase, RiskScore, Return, str, str]:
    return (
        select(ReviewCase, RiskScore, Return, Customer.name, Product.category_group)
        .join(RiskScore, RiskScore.id == ReviewCase.risk_score_id)
        .join(Return, Return.id == ReviewCase.return_id)
        .join(Customer, Customer.id == Return.customer_id)
        .join(OrderItem, OrderItem.id == Return.order_item_id)
        .join(Product, Product.id == OrderItem.product_id)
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
    db: Session,
    *,
    status: CaseStatus,
    category: str | None,
    min_score: int | None,
    sort: QueueSort,
    page: int,
    size: int,
) -> tuple[list[ReviewCaseOut], int]:
    q = _cases()
    if status != "all":
        q = q.where(ReviewCase.status == status)
    if category is not None:
        q = q.where(Product.category_group == category)
    if min_score is not None:
        q = q.where(RiskScore.score >= min_score)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    order = {
        "-score": (RiskScore.score.desc(), ReviewCase.id),
        "created": (ReviewCase.created_at, ReviewCase.id),
        "-refund": (Return.refund_amount.desc(), ReviewCase.id),
    }[sort]
    rows = db.execute(q.order_by(*order).limit(size).offset((page - 1) * size)).all()
    return [_out(r) for r in rows], total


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
