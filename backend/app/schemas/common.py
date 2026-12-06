from typing import Literal

from pydantic import BaseModel, Field

Band = Literal["low", "medium", "high"]
Action = Literal["auto_approve", "refund_after_inspection", "hold_for_review"]


class Page[T](BaseModel):
    """One page of a long list. `total` lets the dashboard draw page numbers."""

    items: list[T]
    total: int = Field(description="Rows matching the filters, across all pages")
    page: int
    size: int
