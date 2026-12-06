"""Numbers for the dashboard's Overview page. All computed in SQL, in Postgres,
so only a few small rows travel to the API."""

from __future__ import annotations

from datetime import date
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import CustomerFeatures, OrderItem, Product, Return, ReviewCase, RiskScore
from app.schemas.analytics import CategoryStat, Summary, TrendPoint
from app.services.returns import latest_scores

Granularity = Literal["day", "week", "month"]


def summary(db: Session) -> Summary:
    total_returns = db.scalar(select(func.count(Return.id))) or 0
    scored = db.scalar(select(func.count(func.distinct(RiskScore.return_id)))) or 0
    avg_ratio = db.scalar(
        select(func.avg(CustomerFeatures.return_ratio)).where(CustomerFeatures.orders_count > 0)
    )
    high_customers = (
        db.scalar(select(func.count()).where(CustomerFeatures.latest_band == "high")) or 0
    )
    open_cases, at_risk = db.execute(
        select(func.count(ReviewCase.id), func.coalesce(func.sum(Return.refund_amount), 0))
        .join(Return, Return.id == ReviewCase.return_id)
        .where(ReviewCase.status == "open")
    ).one()
    fraud, legit = db.execute(
        select(
            func.count().filter(ReviewCase.decision == "fraud"),
            func.count().filter(ReviewCase.decision == "legit"),
        )
    ).one()
    total_scores, by_rules = db.execute(
        select(func.count(RiskScore.id), func.count().filter(RiskScore.scorer == "rules"))
    ).one()
    decided = fraud + legit
    return Summary(
        total_returns=total_returns,
        scored_returns=scored,
        avg_return_ratio=round(float(avg_ratio or 0.0), 4),
        high_risk_customers=high_customers,
        open_review_cases=open_cases,
        refund_at_risk=float(at_risk),
        confirmed_fraud=fraud,
        confirmed_legit=legit,
        review_precision=round(fraud / decided, 4) if decided else None,
        rules_fallback_share=round(by_rules / total_scores, 4) if total_scores else None,
    )


def trends(
    db: Session, granularity: Granularity, start: date | None, end: date | None
) -> list[TrendPoint]:
    latest = latest_scores()
    period = func.date_trunc(granularity, Return.requested_at).label("period")
    q = (
        select(
            period,
            func.count(Return.id),
            func.count().filter(latest.c.band == "high"),
            func.coalesce(func.sum(Return.refund_amount), 0),
        )
        .outerjoin(latest, latest.c.return_id == Return.id)
        .group_by(period)
        .order_by(period)
    )
    if start is not None:
        q = q.where(Return.requested_at >= start)
    if end is not None:
        q = q.where(Return.requested_at < end)
    return [
        TrendPoint(period=p.date(), returns=n, high_risk=h, refund_amount=float(r))
        for p, n, h, r in db.execute(q).all()
    ]


def categories(db: Session) -> list[CategoryStat]:
    latest = latest_scores()
    scored = func.count(latest.c.score)
    high = func.count().filter(latest.c.band == "high")
    q = (
        select(
            Product.category_group,
            func.count(Return.id),
            scored,
            high,
            func.avg(latest.c.score),
            func.coalesce(func.sum(Return.refund_amount), 0),
        )
        .join(OrderItem, OrderItem.id == Return.order_item_id)
        .join(Product, Product.id == OrderItem.product_id)
        .outerjoin(latest, latest.c.return_id == Return.id)
        .group_by(Product.category_group)
        .order_by(func.count(Return.id).desc())
    )
    out = []
    for group, n, n_scored, n_high, avg_score, refund in db.execute(q).all():
        out.append(
            CategoryStat(
                category_group=group,
                returns=n,
                scored=n_scored,
                high_risk=n_high,
                high_risk_rate=round(n_high / n_scored, 4) if n_scored else None,
                avg_score=round(float(avg_score), 1) if avg_score is not None else None,
                refund_amount=float(refund),
            )
        )
    return out
