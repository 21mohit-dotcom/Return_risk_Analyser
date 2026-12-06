from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import Action, Band

Reason = Literal["size_issue", "defective", "not_as_described", "changed_mind", "wrong_item"]


class ScoreRequest(BaseModel):
    """A customer has just asked to return one item of a delivered order."""

    # The example works on the local demo data (`make demo`); try it with ?dry_run=true.
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "customer_id": 9274,
                    "order_id": "329dc72939ca5ca51023e9e8b2d4ca78",
                    "item_seq": 1,
                    "reason": "changed_mind",
                    "reason_text": "dont want",
                    "requested_at": "2018-08-30T10:00:00Z",
                }
            ]
        }
    )

    customer_id: int = Field(gt=0)
    order_id: str = Field(min_length=1, max_length=32)
    item_seq: int = Field(default=1, ge=1, description="Which item of the order (1, 2, ...)")
    reason: Reason
    reason_text: str = Field(default="", max_length=500, description="What the customer typed")
    refund_amount: float | None = Field(
        default=None,
        gt=0,
        description="Amount to refund in R$. Defaults to the item's price plus freight.",
    )
    requested_at: datetime | None = Field(
        default=None,
        description="When the return was requested (UTC). Defaults to now. Set it to replay "
        "the 2017 to 2018 demo data at a past moment.",
    )


class ScoreResponse(BaseModel):
    return_id: int | None = Field(description="The saved return; null for a dry run")
    customer_id: int
    score: int = Field(ge=0, le=100, description="0 to 40 low, 41 to 70 medium, 71 to 100 high")
    fraud_probability: float | None = Field(
        description="Calibrated probability that this return is fraud; null if rules scored it"
    )
    band: Band
    action: Action
    reasons: list[str] = Field(description="Up to 3 plain-language reasons, strongest first")
    scorer: Literal["model", "rules"] = Field(description="'rules' means the model fallback ran")
    model_version: str
    review_case_id: int | None = Field(description="Set when the return was held for review")
    scored_at: datetime
    latency_ms: float
    dry_run: bool = False
