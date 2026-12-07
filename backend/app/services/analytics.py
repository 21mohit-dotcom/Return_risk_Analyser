"""Numbers for the dashboard's Overview page. All computed in SQL, in Postgres,
so only a few small rows travel to the API."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import CustomerFeatures, OrderItem, Product, Return, ReviewCase, RiskScore
from app.schemas.analytics import (
    CategoryReasonCell,
    CategoryStat,
    GroupStat,
    ScoreBucket,
    Summary,
    TrendPoint,
)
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
    db: Session,
    granularity: Granularity,
    start: date | None,
    end: date | None,
    category: str | None = None,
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
    if category is not None:
        q = (
            q.join(OrderItem, OrderItem.id == Return.order_item_id)
            .join(Product, Product.id == OrderItem.product_id)
            .where(Product.category_group == category)
        )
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


def _rate(high: int, scored: int) -> float | None:
    return round(high / scored, 4) if scored else None


def _grouped(db: Session, key: Any, *, needs_product: bool = False) -> list[GroupStat]:
    """Returns grouped by `key`, with how many were scored and came out high risk."""
    latest = latest_scores()
    q = (
        select(
            key.label("key"),
            func.count(Return.id),
            func.count(latest.c.score),
            func.count().filter(latest.c.band == "high"),
            func.avg(latest.c.score),
            func.coalesce(func.sum(Return.refund_amount), 0),
        )
        .outerjoin(latest, latest.c.return_id == Return.id)
        .group_by(key)
        .order_by(key)
    )
    if needs_product:
        q = q.join(OrderItem, OrderItem.id == Return.order_item_id).join(
            Product, Product.id == OrderItem.product_id
        )
    return [
        GroupStat(
            key=str(k),
            returns=n,
            scored=n_scored,
            high_risk=n_high,
            high_risk_rate=_rate(n_high, n_scored),
            avg_score=round(float(avg), 1) if avg is not None else None,
            refund_amount=float(refund),
        )
        for k, n, n_scored, n_high, avg, refund in db.execute(q).all()
    ]


def reasons(db: Session) -> list[GroupStat]:
    """By the reason the customer picked (size issue, changed mind, ...)."""
    return _grouped(db, Return.reason)


# Days between delivery and the return request, in ranges an analyst thinks in.
SPEED_BUCKETS = [
    (0, 1, "0-1 days"),
    (2, 3, "2-3 days"),
    (4, 7, "4-7 days"),
    (8, 14, "8-14 days"),
    (15, 30, "15-30 days"),
]
SPEED_LAST = "31+ days"


def return_speed(db: Session) -> list[GroupStat]:
    """Do returns that come back fast carry more risk? Grouped by days to return."""
    bucket = case(
        *[(Return.days_to_return.between(lo, hi), label) for lo, hi, label in SPEED_BUCKETS],
        else_=SPEED_LAST,
    )
    order = [label for _, _, label in SPEED_BUCKETS] + [SPEED_LAST]
    rows = {g.key: g for g in _grouped(db, bucket)}
    return [rows[label] for label in order if label in rows]


def score_distribution(db: Session) -> list[ScoreBucket]:
    """How the latest scores spread over 0 to 100, in ten buckets (100 joins 90-99)."""
    latest = latest_scores()
    bucket = func.least(latest.c.score // 10, 9).label("bucket")
    counts: dict[int, int] = {
        int(b): n for b, n in db.execute(select(bucket, func.count()).group_by(bucket)).all()
    }
    return [
        ScoreBucket(start=b * 10, end=100 if b == 9 else b * 10 + 9, returns=counts.get(b, 0))
        for b in range(10)
    ]


def category_reasons(db: Session) -> list[CategoryReasonCell]:
    """High-risk share for every category and stated reason pair (a heatmap)."""
    latest = latest_scores()
    scored = func.count(latest.c.score)
    high = func.count().filter(latest.c.band == "high")
    q = (
        select(Product.category_group, Return.reason, func.count(Return.id), scored, high)
        .join(OrderItem, OrderItem.id == Return.order_item_id)
        .join(Product, Product.id == OrderItem.product_id)
        .outerjoin(latest, latest.c.return_id == Return.id)
        .group_by(Product.category_group, Return.reason)
        .order_by(Product.category_group, Return.reason)
    )
    return [
        CategoryReasonCell(
            category_group=g,
            reason=r,
            returns=n,
            scored=n_scored,
            high_risk=n_high,
            high_risk_rate=_rate(n_high, n_scored),
        )
        for g, r, n, n_scored, n_high in db.execute(q).all()
    ]
