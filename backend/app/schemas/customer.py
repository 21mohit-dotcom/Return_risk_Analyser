from datetime import date, datetime

from pydantic import BaseModel

from app.schemas.common import Band
from app.schemas.returns import ReturnSummary, RiskScoreOut


class CustomerListItem(BaseModel):
    id: int
    name: str
    email: str
    city: str
    state: str
    signup_date: date
    orders_count: int
    returns_count: int
    return_ratio: float
    refund_total: float
    top_return_category: str | None
    latest_score: int | None
    latest_band: Band | None
    max_score: int | None
    confirmed_fraud_cases: int


class CustomerFlags(BaseModel):
    vague_reason_returns: int
    failed_inspections: int
    confirmed_fraud_cases: int
    high_risk_returns: int


class CustomerDetail(CustomerListItem):
    payment_pref: str
    last_return_at: datetime | None
    flags: CustomerFlags
    returns: list[ReturnSummary]
    score_history: list[RiskScoreOut]
