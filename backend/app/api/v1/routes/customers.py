"""Customer list and profile, for the dashboard's Customers pages."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas.common import Band, Page
from app.schemas.customer import CustomerDetail, CustomerListItem
from app.services.customers import CustomerSort, customer_detail, list_customers

router = APIRouter(prefix="/customers", tags=["customers"])


@router.get("")
def get_customers(
    db: DbSession,
    _: CurrentUser,
    band: Annotated[Band | None, Query(description="Band of the latest score")] = None,
    category: Annotated[
        str | None, Query(description="Returned at least one item of this category group")
    ] = None,
    min_ratio: Annotated[float | None, Query(ge=0, le=10)] = None,
    min_returns: Annotated[int | None, Query(ge=0)] = None,
    q: Annotated[str | None, Query(max_length=100, description="Name or email contains")] = None,
    sort: CustomerSort = "-score",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> Page[CustomerListItem]:
    """Example: `/customers?band=high&category=fashion&min_ratio=0.3&sort=-score&page=1`"""
    items, total = list_customers(
        db,
        band=band,
        category=category,
        min_ratio=min_ratio,
        min_returns=min_returns,
        q=q,
        sort=sort,
        page=page,
        size=size,
    )
    return Page(items=items, total=total, page=page, size=size)


@router.get("/{customer_id}", responses={404: {"description": "Customer not found"}})
def get_customer(customer_id: int, db: DbSession, _: CurrentUser) -> CustomerDetail:
    """Profile, summary numbers, flags, recent returns and score history."""
    return customer_detail(db, customer_id)
