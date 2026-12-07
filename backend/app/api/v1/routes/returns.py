"""Look up returns."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.deps import Comparison, CurrentUser, DbSession, Scorer
from app.schemas.common import Band, Page
from app.schemas.compare import Comparison as ComparisonOut
from app.schemas.returns import ReturnDetail, ReturnSummary
from app.services.returns import compare_return, list_returns, return_detail

router = APIRouter(prefix="/returns", tags=["returns"])

ReturnStatus = Literal["closed", "approved", "awaiting_inspection", "on_hold", "rejected"]


@router.get("")
def get_returns(
    db: DbSession,
    _: CurrentUser,
    customer_id: int | None = None,
    status: ReturnStatus | None = None,
    band: Band | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> Page[ReturnSummary]:
    items, total = list_returns(
        db, customer_id=customer_id, status=status, band=band, page=page, size=size
    )
    return Page(items=items, total=total, page=page, size=size)


@router.get("/{return_id}", responses={404: {"description": "Return not found"}})
def get_return(return_id: int, db: DbSession, _: CurrentUser) -> ReturnDetail:
    """One return with every score it got and the features the latest score used."""
    return return_detail(db, return_id)


@router.get("/{return_id}/compare", responses={404: {"description": "Return not found"}})
def compare_models(
    return_id: int, db: DbSession, _: CurrentUser, scorer: Scorer, comparison: Comparison
) -> ComparisonOut:
    """What every model from the training race thinks of this return, side by side.
    Only the production model's score decides; the others are for comparison."""
    return compare_return(db, comparison, scorer.family, return_id)
