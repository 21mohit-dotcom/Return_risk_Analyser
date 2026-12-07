"""Collects every v1 route module into one router.

Versioning the URL (`/api/v1/...`) lets us ship breaking changes as `/api/v2`
later without breaking existing clients such as the dashboard.
"""

from fastapi import APIRouter

from app.api.v1.routes import (
    admin,
    analytics,
    auth,
    customers,
    export,
    health,
    model,
    returns,
    review,
    rules,
    score,
)

api_router = APIRouter()
for module in (
    health,
    auth,
    score,
    customers,
    returns,
    review,
    analytics,
    rules,
    export,
    admin,
    model,
):
    api_router.include_router(module.router)
