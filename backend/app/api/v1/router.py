"""Collects every v1 route module into one router.

Versioning the URL (`/api/v1/...`) lets us ship breaking changes as `/api/v2`
later without breaking existing clients such as the dashboard.
"""

from fastapi import APIRouter

from app.api.v1.routes import health

api_router = APIRouter()
api_router.include_router(health.router)
