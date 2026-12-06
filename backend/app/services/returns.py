"""Read returns with their product and latest score."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.models import OrderItem, Product, Return, ReviewCase, RiskScore
from app.schemas.returns import ReturnDetail, ReturnSummary, RiskScoreOut
from app.services.errors import NotFoundError


def latest_scores() -> Any:
    """Subquery: the most recent score of each return (DISTINCT ON keeps the first
    row per return_id in the ORDER BY order, i.e. the newest)."""
    return (
        select(RiskScore.return_id, RiskScore.score, RiskScore.band)
        .ext(distinct_on(RiskScore.return_id))
        .order_by(RiskScore.return_id, RiskScore.scored_at.desc(), RiskScore.id.desc())
        .subquery("latest")
    )


def returns_query() -> Select[Any]:
    latest = latest_scores()
    return (
        select(
            Return,
            OrderItem.order_id,
            OrderItem.product_id,
            Product.category,
            Product.category_group,
            latest.c.score,
            latest.c.band,
        )
        .join(OrderItem, OrderItem.id == Return.order_item_id)
        .join(Product, Product.id == OrderItem.product_id)
        .outerjoin(latest, latest.c.return_id == Return.id)
    )


def to_summary(row: Any) -> ReturnSummary:
    r: Return = row[0]
    return ReturnSummary(
        id=r.id,
        customer_id=r.customer_id,
        order_id=row.order_id,
        product_id=row.product_id,
        category=row.category,
        category_group=row.category_group,
        requested_at=r.requested_at,
        days_to_return=r.days_to_return,
        reason=r.reason,
        reason_text=r.reason_text,
        refund_amount=float(r.refund_amount),
        inspection_result=r.inspection_result,
        status=r.status,
        latest_score=row.score,
        latest_band=row.band,
    )


def list_returns(
    db: Session,
    *,
    customer_id: int | None,
    status: str | None,
    band: str | None,
    page: int,
    size: int,
) -> tuple[list[ReturnSummary], int]:
    q = returns_query()
    if customer_id is not None:
        q = q.where(Return.customer_id == customer_id)
    if status is not None:
        q = q.where(Return.status == status)
    if band is not None:
        q = q.where(q.selected_columns.band == band)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.execute(
        q.order_by(Return.requested_at.desc(), Return.id.desc())
        .limit(size)
        .offset((page - 1) * size)
    ).all()
    return [to_summary(r) for r in rows], total


def return_detail(db: Session, return_id: int) -> ReturnDetail:
    row = db.execute(returns_query().where(Return.id == return_id)).one_or_none()
    if row is None:
        raise NotFoundError(f"Return {return_id} not found.")
    scores = db.scalars(
        select(RiskScore)
        .where(RiskScore.return_id == return_id)
        .order_by(RiskScore.scored_at.desc(), RiskScore.id.desc())
    ).all()
    case = db.scalar(
        select(ReviewCase).where(ReviewCase.return_id == return_id).order_by(ReviewCase.id.desc())
    )
    return ReturnDetail(
        **to_summary(row).model_dump(),
        scores=[RiskScoreOut.model_validate(s) for s in scores],
        features=scores[0].features if scores else None,
        review_case_id=case.id if case else None,
        review_decision=case.decision if case else None,
    )
