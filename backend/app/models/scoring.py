"""Tables written by the scoring API (Phase 3).

risk_scores        one row per score the API gave (a return can be scored again later)
review_cases       a held return waiting for, or carrying, an analyst's verdict
rules              the rule baseline's weights, editable by admins
customer_features  one summary row per customer for the dashboard's customer list
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class RiskScore(Base):
    __tablename__ = "risk_scores"
    __table_args__ = (
        # The review queue sorts by "highest score first". With an index on score,
        # Postgres reads the top rows straight from the index (walking it backwards for
        # DESC) instead of sorting every score on each request.
        Index("ix_risk_scores_score", "score"),
        Index("ix_risk_scores_customer_scored", "customer_id", "scored_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    return_id: Mapped[int] = mapped_column(ForeignKey("returns.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    score: Mapped[int] = mapped_column(SmallInteger)  # 0 to 100
    fraud_probability: Mapped[float | None] = mapped_column(Float)  # None for rule scores
    band: Mapped[str] = mapped_column(String(8))  # low, medium or high
    action: Mapped[str] = mapped_column(String(32))
    scorer: Mapped[str] = mapped_column(String(8))  # "model" or "rules" (the fallback)
    model_version: Mapped[str] = mapped_column(String(64))
    # The top reasons as a JSON list of sentences. JSONB is Postgres's binary JSON type.
    top_reasons: Mapped[list[str]] = mapped_column(JSONB)
    # The exact feature values the scorer saw: lets anyone replay or audit a decision,
    # and become training rows once an analyst labels the case.
    features: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Sent by the caller so a retried request returns the first answer, not a second score.
    idempotency_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    source: Mapped[str] = mapped_column(String(16))  # "api" or "batch"
    latency_ms: Mapped[float | None] = mapped_column(Float)
    scored_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ReviewCase(TimestampMixin, Base):
    __tablename__ = "review_cases"
    __table_args__ = (Index("ix_review_cases_status", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    risk_score_id: Mapped[int] = mapped_column(ForeignKey("risk_scores.id"), unique=True)
    return_id: Mapped[int] = mapped_column(ForeignKey("returns.id"), index=True)
    status: Mapped[str] = mapped_column(String(8), server_default="open")  # open or decided
    decision: Mapped[str | None] = mapped_column(String(8))  # fraud or legit
    notes: Mapped[str | None] = mapped_column(Text)
    analyst_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)


class Rule(TimestampMixin, Base):
    """One rule of the baseline scorer. The *condition* lives in code
    (returnguard_ml.scoring.rules); admins can change its weight or switch it off."""

    __tablename__ = "rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(48), unique=True)
    description: Mapped[str] = mapped_column(String(160))
    weight: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default="true")


class CustomerFeatures(Base):
    """A per-customer summary, refreshed in bulk by a job and after each new score.

    The model's own features are NOT stored here: many depend on the moment of the
    return ("returns in the last 7 days"), so a stored copy would be stale. The API
    computes them fresh from the customer's history (cached in Redis) instead.
    """

    __tablename__ = "customer_features"
    __table_args__ = (
        Index("ix_customer_features_latest_score", "latest_score"),
        Index("ix_customer_features_return_ratio", "return_ratio"),
    )

    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), primary_key=True)
    orders_count: Mapped[int] = mapped_column(Integer)
    returns_count: Mapped[int] = mapped_column(Integer)
    return_ratio: Mapped[float] = mapped_column(Float)
    refund_total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    vague_reason_returns: Mapped[int] = mapped_column(Integer)
    failed_inspections: Mapped[int] = mapped_column(Integer)
    top_return_category: Mapped[str | None] = mapped_column(String(16))
    last_return_at: Mapped[datetime | None] = mapped_column(DateTime)
    latest_score: Mapped[int | None] = mapped_column(SmallInteger)
    latest_band: Mapped[str | None] = mapped_column(String(8), index=True)
    max_score: Mapped[int | None] = mapped_column(SmallInteger)
    confirmed_fraud_cases: Mapped[int] = mapped_column(Integer, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
