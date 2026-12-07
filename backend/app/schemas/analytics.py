from datetime import date

from pydantic import BaseModel, Field


class Summary(BaseModel):
    total_returns: int
    scored_returns: int
    avg_return_ratio: float = Field(description="Mean of returns / orders across customers")
    high_risk_customers: int = Field(description="Customers whose latest score is high")
    open_review_cases: int
    refund_at_risk: float = Field(description="R$ refunds held in open review cases")
    confirmed_fraud: int
    confirmed_legit: int
    review_precision: float | None = Field(
        description="Share of decided cases that analysts confirmed as fraud"
    )
    rules_fallback_share: float | None = Field(
        description="Share of scores made by the rule fallback instead of the model"
    )


class TrendPoint(BaseModel):
    period: date
    returns: int
    high_risk: int
    refund_amount: float


class CategoryStat(BaseModel):
    category_group: str
    returns: int
    scored: int
    high_risk: int
    high_risk_rate: float | None
    avg_score: float | None
    refund_amount: float


class GroupStat(BaseModel):
    """Returns grouped by one property (stated reason, how fast it came back, ...)."""

    key: str
    returns: int
    scored: int
    high_risk: int
    high_risk_rate: float | None
    avg_score: float | None
    refund_amount: float


class ScoreBucket(BaseModel):
    start: int = Field(description="Lowest score in the bucket (0, 10, ... 90)")
    end: int = Field(description="Highest score in the bucket (9, 19, ... 100)")
    returns: int


class CategoryReasonCell(BaseModel):
    """One cell of the category x stated reason grid."""

    category_group: str
    reason: str
    returns: int
    scored: int
    high_risk: int
    high_risk_rate: float | None
