from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.common import Band


class RiskScoreOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    return_id: int
    score: int
    fraud_probability: float | None
    band: Band
    action: str
    scorer: str
    model_version: str
    top_reasons: list[str]
    source: str
    scored_at: datetime


class ReturnSummary(BaseModel):
    id: int
    customer_id: int
    order_id: str
    product_id: str
    category: str
    category_group: str
    requested_at: datetime
    days_to_return: int
    reason: str
    reason_text: str
    refund_amount: float
    inspection_result: str | None
    status: str
    latest_score: int | None
    latest_band: Band | None


class ReturnDetail(ReturnSummary):
    scores: list[RiskScoreOut]
    features: dict[str, object] | None
    review_case_id: int | None
    review_decision: str | None
