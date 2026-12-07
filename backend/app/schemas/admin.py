from datetime import date, datetime

from pydantic import BaseModel, Field

from app.schemas.auth import Role


class AnalystActivity(BaseModel):
    user_id: int
    email: str
    full_name: str
    role: Role
    is_active: bool
    decided: int
    fraud: int
    legit: int
    last_decided_at: datetime | None


class DecisionDay(BaseModel):
    day: date
    fraud: int
    legit: int


class Activity(BaseModel):
    analysts: list[AnalystActivity]
    decisions_by_day: list[DecisionDay] = Field(description="Last 30 days with decisions")
    open_cases: int
    oldest_open_case_at: datetime | None


class VersionCount(BaseModel):
    model_version: str
    scorer: str
    scores: int
    last_scored_at: datetime


class ScoringStats(BaseModel):
    total_scores: int
    api_scores: int = Field(description="Scored live through POST /score/return")
    batch_scores: int = Field(description="Scored by the batch job")
    rules_scores: int = Field(description="Scored by the rule fallback instead of the model")
    latency_p50_ms: float | None = Field(description="Median API scoring time (live scores)")
    latency_p95_ms: float | None
    versions: list[VersionCount]
    last_scored_at: datetime | None
