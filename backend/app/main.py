"""FastAPI application entry point.

Run locally with:  uv run uvicorn app.main:app --reload
Interactive API docs are then at http://localhost:8000/docs
"""

import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.backoff import NoBackoff
from redis.retry import Retry

from app import __version__
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.logging import configure_logging, request_id_var
from app.ml.bundle import ensure_model_bundle
from app.ml.cache import HistoryCache
from app.ml.compare import ModelComparison
from app.ml.scorer import ReturnScorer
from app.services.errors import ServiceError

log = logging.getLogger("app.access")

DESCRIPTION = """
Real-time return-fraud risk scoring.

**How to try it here:** click **Authorize**, log in with a demo user (see the
README), then call `POST /api/v1/score/return`. Machine callers send an
`X-API-Key` header instead.
"""


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Runs once at startup (before `yield`) and once at shutdown (after it).

    The model is loaded here, ONCE, not on every request: unpickling it takes
    about a second, scoring with it takes milliseconds.
    """
    # On a fresh cloud server models/ is empty: fetch it once (no-op locally).
    ensure_model_bundle(settings.model_bundle_url, settings.model_path)
    app.state.scorer = ReturnScorer.from_path(settings.model_path, settings.medium_band_ratio)
    app.state.comparison = ModelComparison(
        settings.compare_dir or settings.model_path.parent / "compare",
        settings.medium_band_ratio,
    )
    # Fail fast: if Redis is down, skip the cache at once instead of retrying for
    # seconds (redis-py retries 3 times with backoff by default).
    client = redis.Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=0.5,
        socket_timeout=0.5,
        retry=Retry(NoBackoff(), 0),
    )
    app.state.history_cache = HistoryCache(client, settings.feature_cache_seconds)
    yield
    client.close()


async def request_context(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Give every request an id, time it, and write one access-log line."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
    token = request_id_var.set(request_id)
    started = time.perf_counter()
    try:
        response = await call_next(request)
    finally:
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
    response.headers["X-Request-ID"] = request_id
    response.headers["Server-Timing"] = f"app;dur={duration_ms}"
    log.info(
        "request",
        extra={
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "duration_ms": duration_ms,
        },
    )
    request_id_var.reset(token)
    return response


async def service_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Business errors (not found, conflict, invalid) become clean JSON errors."""
    assert isinstance(exc, ServiceError)  # noqa: S101
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


def create_app() -> FastAPI:
    """App factory: building the app in a function makes it easy to create a
    fresh instance in tests with different settings."""
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=settings.cors_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "Idempotent-Replayed", "X-Scored-By"],
    )
    app.middleware("http")(request_context)
    app.add_exception_handler(ServiceError, service_error_handler)
    app.include_router(api_router, prefix="/api/v1")
    return app


app = create_app()
