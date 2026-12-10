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
    monitoring,
    returns,
    review,
    rules,
    score,
)
from app.core.rate_limit import DefaultLimit

api_router = APIRouter()
# Health probes are never rate limited: a 429 would make the platform restart a
# healthy API. Scoring sets its own limits per endpoint (see routes/score.py).
api_router.include_router(health.router)
api_router.include_router(score.router)
for module in (
    auth,
    customers,
    returns,
    review,
    analytics,
    rules,
    export,
    admin,
    model,
    monitoring,
):
    # Every caller gets RATE_LIMIT_DEFAULT requests a minute on each of these endpoints.
    api_router.include_router(module.router, dependencies=[DefaultLimit])
