"""CSV downloads."""

import csv
import io

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.api.deps import CurrentUser, DbSession
from app.services.customers import list_customers

router = APIRouter(prefix="/export", tags=["export"])

_FIELDS = [
    "id",
    "name",
    "email",
    "city",
    "state",
    "orders_count",
    "returns_count",
    "return_ratio",
    "refund_total",
    "top_return_category",
    "latest_score",
    "latest_band",
    "max_score",
    "confirmed_fraud_cases",
]


@router.get(
    "/flagged.csv",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/csv": {}}, "description": "CSV file"}},
)
def flagged_csv(db: DbSession, _: CurrentUser, limit: int = 5000) -> StreamingResponse:
    """Customers whose latest score is high, riskiest first."""
    items, _total = list_customers(
        db,
        band="high",
        category=None,
        min_ratio=None,
        min_returns=None,
        q=None,
        sort="-score",
        page=1,
        size=min(max(limit, 1), 50_000),
    )
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for item in items:
        writer.writerow(item.model_dump())
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="flagged_customers.csv"'},
    )
