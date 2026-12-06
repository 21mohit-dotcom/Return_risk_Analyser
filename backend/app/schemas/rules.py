from pydantic import BaseModel, ConfigDict, Field


class RuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    weight: int
    enabled: bool


class RuleUpdate(BaseModel):
    weight: int | None = Field(default=None, ge=0, le=100)
    enabled: bool | None = None
