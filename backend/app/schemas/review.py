from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import Band

Decision = Literal["fraud", "legit"]


class ReviewCaseOut(BaseModel):
    id: int
    status: Literal["open", "decided"]
    decision: Decision | None
    notes: str | None
    analyst_id: int | None
    decided_at: datetime | None
    created_at: datetime
    return_id: int
    customer_id: int
    customer_name: str
    score: int
    band: Band
    reasons: list[str]
    refund_amount: float
    category_group: str
    reason: str
    reason_text: str
    requested_at: datetime


class DecisionIn(BaseModel):
    decision: Decision = Field(description="fraud: refuse the refund. legit: approve it.")
    notes: str | None = Field(default=None, max_length=2000)


class LabelRow(BaseModel):
    """One analyst verdict, in the shape external tools can read (the in-repo
    retraining job reads the database directly)."""

    return_id: int
    is_fraud: bool
    decided_at: datetime
    model_version: str
    score: int


class QueueFacet(BaseModel):
    key: str
    cases: int
    refund_amount: float


class QueueCounts(BaseModel):
    """How the queue splits up, so analysts can pick a slice instead of paging."""

    cases: int
    refund_amount: float
    by_category: list[QueueFacet]
    by_reason: list[QueueFacet]
    by_score: list[QueueFacet] = Field(description="Score ranges: 71-79, 80-89, 90-100")
