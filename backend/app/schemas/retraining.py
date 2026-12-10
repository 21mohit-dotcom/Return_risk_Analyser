from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class HoldoutMetrics(BaseModel):
    pr_auc: float | None
    roc_auc: float | None
    recall_at_80_precision: float | None
    precision: float
    recall: float
    hold_rate: float
    total_cost: float
    fraud_refunds_lost: float
    threshold: float
    # Added after the first runs were recorded, so older entries in runs.json lack them.
    fraud_caught: int | None = Field(None, description="Fraud returns held at the threshold")
    fraud_missed: int | None = Field(None, description="Fraud returns let through")
    false_alarms: int | None = Field(None, description="Honest returns held")
    held: int | None = Field(None, description="All returns held")
    fraud_refunds_saved: float | None = None
    review_cost: float | None = Field(None, description="R$ of analyst time on held returns")
    friction_cost: float | None = Field(None, description="R$ of goodwill lost on honest holds")


class RunModel(BaseModel):
    version: str
    family: str
    trained_at: str | None
    metrics: HoldoutMetrics


class SplitRows(BaseModel):
    rows: int
    fraud: int
    analyst: int = Field(description="Rows whose label is an analyst verdict")


class GateCheck(BaseModel):
    name: Literal["pr_auc", "cost"]
    passed: bool
    detail: str


class RetrainRun(BaseModel):
    """One retraining run, as the job recorded it (models/retraining/runs.json)."""

    id: int
    started_at: datetime
    finished_at: datetime
    outcome: Literal["promoted", "kept", "dry_run"]
    checks: list[GateCheck] = Field(description="The promotion gate, check by check")
    champion: RunModel
    challenger: RunModel
    holdout_from: date = Field(description="Holdout: returns from this date on, half the customers")
    data_end: date
    rows: dict[str, SplitRows] = Field(description="train, calibration and holdout")
    analyst_labels: int = Field(description="Analyst verdicts available to this run")
    new_analyst_labels: int = Field(description="Verdicts recorded since the previous run")
    label_conflicts: int = Field(description="Verdicts that disagree with the inspection label")
    labels_through: datetime | None = Field(description="Latest verdict included")


class RetrainPolicy(BaseModel):
    holdout_share: float
    calibration_share: float
    min_new_labels: int
    max_pr_auc_drop: float


class LabelWeek(BaseModel):
    week: date
    fraud: int
    legit: int


class FeedbackLabels(BaseModel):
    """Analyst verdicts as training labels, live from the database."""

    total: int
    fraud: int
    legit: int
    since_last_run: int = Field(description="Not yet seen by any retraining run")
    disagree_with_inspection: int
    by_week: list[LabelWeek] = Field(description="Last 12 weeks with verdicts")


class LiveModel(BaseModel):
    version: str
    family: str | None
    threshold: float | None
    trained_at: str | None
    source: Literal["training", "retraining", "rules"]


class RetrainingOverview(BaseModel):
    live: LiveModel
    labels: FeedbackLabels
    policy: RetrainPolicy
    runs: list[RetrainRun] = Field(description="Newest first")
