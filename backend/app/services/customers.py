"""Customer list (filtered, sorted, paginated) and customer profile."""

from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from app.models import Customer, CustomerFeatures, OrderItem, Product, Return, RiskScore
from app.schemas.customer import CustomerDetail, CustomerFlags, CustomerListItem
from app.schemas.returns import RiskScoreOut
from app.services.errors import NotFoundError
from app.services.returns import returns_query, to_summary

CustomerSort = Literal[
    "score", "-score", "return_ratio", "-return_ratio", "returns", "-returns", "refund", "-refund"
]

_SORT_COLUMNS = {
    "score": CustomerFeatures.latest_score,
    "return_ratio": CustomerFeatures.return_ratio,
    "returns": CustomerFeatures.returns_count,
    "refund": CustomerFeatures.refund_total,
}


def _item(c: Customer, f: CustomerFeatures) -> dict[str, Any]:
    return {
        "id": c.id,
        "name": c.name,
        "email": c.email,
        "city": c.city,
        "state": c.state,
        "signup_date": c.signup_date,
        "orders_count": f.orders_count,
        "returns_count": f.returns_count,
        "return_ratio": round(f.return_ratio, 4),
        "refund_total": float(f.refund_total),
        "top_return_category": f.top_return_category,
        "latest_score": f.latest_score,
        "latest_band": f.latest_band,
        "max_score": f.max_score,
        "confirmed_fraud_cases": f.confirmed_fraud_cases,
    }


def list_customers(
    db: Session,
    *,
    band: str | None,
    category: str | None,
    min_ratio: float | None,
    min_returns: int | None,
    q: str | None,
    sort: CustomerSort,
    page: int,
    size: int,
) -> tuple[list[CustomerListItem], int]:
    stmt = select(Customer, CustomerFeatures).join(
        CustomerFeatures, CustomerFeatures.customer_id == Customer.id
    )
    if band is not None:
        stmt = stmt.where(CustomerFeatures.latest_band == band)
    if min_ratio is not None:
        stmt = stmt.where(CustomerFeatures.return_ratio >= min_ratio)
    if min_returns is not None:
        stmt = stmt.where(CustomerFeatures.returns_count >= min_returns)
    if category is not None:
        # Customers who returned at least one item from this category group.
        returned_in = (
            select(Return.id)
            .join(OrderItem, OrderItem.id == Return.order_item_id)
            .join(Product, Product.id == OrderItem.product_id)
            .where(Return.customer_id == Customer.id, Product.category_group == category)
        )
        stmt = stmt.where(exists(returned_in))
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(Customer.name).like(like), Customer.email.like(like)))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    column = _SORT_COLUMNS[sort.lstrip("-")]
    order = column.desc().nulls_last() if sort.startswith("-") else column.asc().nulls_last()
    rows = db.execute(stmt.order_by(order, Customer.id).limit(size).offset((page - 1) * size)).all()
    return [CustomerListItem(**_item(c, f)) for c, f in rows], total


def customer_detail(db: Session, customer_id: int, history_limit: int = 50) -> CustomerDetail:
    row = db.execute(
        select(Customer, CustomerFeatures)
        .outerjoin(CustomerFeatures, CustomerFeatures.customer_id == Customer.id)
        .where(Customer.id == customer_id)
    ).one_or_none()
    if row is None:
        raise NotFoundError(f"Customer {customer_id} not found.")
    c, f = row
    if f is None:  # summary not built yet (run the batch job); show zeros
        f = CustomerFeatures(
            customer_id=c.id,
            orders_count=0,
            returns_count=0,
            return_ratio=0.0,
            refund_total=0,
            vague_reason_returns=0,
            failed_inspections=0,
            confirmed_fraud_cases=0,
        )
    returns = db.execute(
        returns_query()
        .where(Return.customer_id == customer_id)
        .order_by(Return.requested_at.desc())
        .limit(history_limit)
    ).all()
    scores = db.scalars(
        select(RiskScore)
        .where(RiskScore.customer_id == customer_id)
        .order_by(RiskScore.scored_at.desc(), RiskScore.id.desc())
        .limit(history_limit)
    ).all()
    high = db.scalar(
        select(func.count(func.distinct(RiskScore.return_id))).where(
            RiskScore.customer_id == customer_id, RiskScore.band == "high"
        )
    )
    return CustomerDetail(
        **_item(c, f),
        payment_pref=c.payment_pref,
        last_return_at=f.last_return_at,
        flags=CustomerFlags(
            vague_reason_returns=f.vague_reason_returns,
            failed_inspections=f.failed_inspections,
            confirmed_fraud_cases=f.confirmed_fraud_cases,
            high_risk_returns=high or 0,
        ),
        returns=[to_summary(r) for r in returns],
        score_history=[RiskScoreOut.model_validate(s) for s in scores],
    )
