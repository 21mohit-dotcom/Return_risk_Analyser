from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

HealthStatus = Literal["healthy", "warning", "problem", "idle"]
DriftStatus = Literal["stable", "watch", "drift", "not_enough_data"]


class MinutePoint(BaseModel):
    minute: datetime
    requests: int
    errors: int = Field(description="Answers with status 500 or above")
    p95_ms: float | None


class EndpointStat(BaseModel):
    method: str
    route: str
    requests: int
    errors: int
    rate_limited: int
    p95_ms: float


class ScoringStats24h(BaseModel):
    saved_scores: int = Field(description="Real-time scores saved in the last 24 hours")
    rules_fallback: int = Field(description="Of those, scored by the rule fallback")
    p50_ms: float | None
    p95_ms: float | None
    high_share: float | None = Field(description="Share of those scores in the high band")


class ApiHealth(BaseModel):
    """How the API itself is doing, from this process's last requests."""

    status: HealthStatus
    findings: list[str] = Field(description="Plain-language sentences, worst first")
    window_minutes: int
    process_started_at: datetime
    requests: int
    errors: int = Field(description="Status 500 or above: the API's fault")
    client_errors: int = Field(description="Status 400 to 499 except 429: the caller's fault")
    rate_limited: int = Field(description="Status 429: refused for sending too many")
    error_rate: float
    p50_ms: float | None
    p95_ms: float | None
    p99_ms: float | None
    per_minute: list[MinutePoint]
    endpoints: list[EndpointStat]
    scoring: ScoringStats24h
    model_version: str
    scorer: Literal["model", "rules"]


class Period(BaseModel):
    start: datetime
    end: datetime
    returns: int
    avg_score: float | None
    high_share: float | None
    model_versions: list[str]


class ScoreBin(BaseModel):
    label: str
    reference_share: float
    current_share: float


class FeatureDrift(BaseModel):
    name: str
    label: str = Field(description="What the feature means, in plain words")
    psi: float
    status: Literal["stable", "watch", "drift"]
    reference: str = Field(description="Typical value in the reference period")
    current: str = Field(description="Typical value in the current period")


class DriftReport(BaseModel):
    """Is the model seeing different returns now than when it started?"""

    status: DriftStatus
    summary: str
    checked_at: datetime
    reference: Period | None
    current: Period | None
    score_psi: float | None
    score_status: Literal["stable", "watch", "drift"] | None
    score_bins: list[ScoreBin]
    features: list[FeatureDrift] = Field(description="Most drifted first")
    notes: list[str]
    thresholds: dict[str, float] = Field(description="PSI cut-offs for watch and drift")
