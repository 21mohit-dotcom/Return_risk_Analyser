from pydantic import BaseModel, Field

from app.schemas.common import Band


class ModelOpinion(BaseModel):
    """What one model thinks of the same return. Only the production model decides."""

    model: str = Field(description="Model family, e.g. CatBoost or Rule baseline")
    fraud_probability: float | None = Field(description="Calibrated; null for the rules")
    score: int = Field(ge=0, le=100, description="On the same 0 to 100 scale as production")
    band: Band
    would_hold: bool = Field(description="Would this model send the return to review?")
    threshold: float | None = Field(description="This model's own hold threshold (probability)")
    test_pr_auc: float | None = Field(description="How well it ranked fraud on the test months")
    is_production: bool


class Comparison(BaseModel):
    return_id: int | None
    opinions: list[ModelOpinion] = Field(description="Production model first, then by score")
    note: str | None = Field(description="Why a model is missing, if one is")
