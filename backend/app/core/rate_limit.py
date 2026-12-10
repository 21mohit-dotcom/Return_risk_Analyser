"""Rate limiting: stop one caller from sending more requests than the API can serve.

Why an API needs it:
- **Password guessing.** Without a limit, a script can try thousands of passwords a
  minute on /auth/login. 10 tries a minute per IP makes that useless.
- **A runaway client.** A bug in the checkout service that retries in a loop would
  fill every worker and slow the API down for everyone else (a "noisy neighbour").
- **Cost.** Each score costs CPU (features + SHAP). A limit caps what one caller can spend.

How it works:
1. For every request we work out WHO is calling (the "key"): the checkout service
   (its API key), a logged-in user (from the token), or else the IP address.
2. Redis keeps the times of each key's recent requests per endpoint: a *moving
   window* ("how many in the last 60 seconds"). Redis is shared, so 3 API
   containers enforce one limit together, not 3 separate ones.
3. Over the limit: 429 Too Many Requests with a `Retry-After` header (seconds to
   wait). Under it: the request goes through with `X-RateLimit-Limit` and
   `X-RateLimit-Remaining` headers, so a client can slow down before it is refused.

If Redis is down, the limiter counts in this process's memory instead of failing:
a broken limiter must never take the whole API down.

The counting engine is the `limits` library (the one slowapi is built on). We call
it from a FastAPI dependency instead of slowapi's middleware, because that
middleware cannot see routes inside included routers in FastAPI 0.165+, so its
default limits silently never applied. A dependency also runs BEFORE the database
session and the endpoint, so a refused request costs almost nothing.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import logging
import math
import threading
import time
from collections.abc import Callable
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from limits import RateLimitItem, parse
from limits.storage import MemoryStorage, storage_from_string
from limits.strategies import MovingWindowRateLimiter

from app.core.config import settings
from app.core.security import decode_access_token

log = logging.getLogger(__name__)

KEY_PREFIX = "rg:ratelimit"
RETRY_STORAGE_SECONDS = 30  # after Redis fails, try it again this often


def _digest(secret: str) -> str:
    """Never store a raw API key or token in Redis: a short hash identifies it just as well."""
    return hashlib.sha256(secret.encode()).hexdigest()[:16]


def ip_key(request: Request) -> str:
    # Behind a proxy (Render, nginx) run uvicorn with --proxy-headers so this is the
    # caller's address, not the proxy's.
    return f"ip:{request.client.host if request.client else 'unknown'}"


def caller_key(request: Request) -> str:
    """Who is calling. Only a VALID key or token counts as an identity: otherwise an
    attacker could send a new fake token each time to get a fresh limit."""
    api_key = request.headers.get("X-API-Key")
    if api_key and any(
        hmac.compare_digest(api_key.encode(), k.encode()) for k in settings.service_api_keys
    ):
        return f"service:{_digest(api_key)}"
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        try:
            return f"user:{decode_access_token(auth[7:])['sub']}"
        except (jwt.InvalidTokenError, KeyError):
            pass
    return ip_key(request)


class RateLimiter:
    """A moving-window limiter on Redis, with an in-memory fallback."""

    def __init__(self, storage_uri: str) -> None:
        self.storage_uri = storage_uri
        self._memory = MovingWindowRateLimiter(MemoryStorage())
        self._primary: MovingWindowRateLimiter | None = None
        self._down_until = 0.0
        self._lock = threading.Lock()

    def _shared(self) -> MovingWindowRateLimiter | None:
        """The Redis limiter, or None while Redis is known to be down."""
        if time.monotonic() < self._down_until:
            return None
        if self._primary is None:
            with self._lock:
                if self._primary is None:
                    options: dict[str, Any] = {}
                    if self.storage_uri.startswith(("redis://", "rediss://")):
                        # Fail fast: a slow Redis must not make every request slow.
                        options = {"socket_connect_timeout": 0.5, "socket_timeout": 0.5}
                    storage = storage_from_string(self.storage_uri, **options)
                    self._primary = MovingWindowRateLimiter(storage)
        return self._primary

    def hit(self, item: RateLimitItem, *identifiers: str) -> tuple[bool, int, float]:
        """Count one request. Returns (allowed, remaining, seconds until a slot frees)."""
        ids = (KEY_PREFIX, *identifiers)
        shared = self._shared()
        if shared is not None:
            try:
                allowed = shared.hit(item, *ids)
                stats = shared.get_window_stats(item, *ids)
                return allowed, stats.remaining, max(0.0, stats.reset_time - time.time())
            except Exception:  # any storage error: count locally instead of failing
                log.warning("rate limit storage unreachable, counting in memory for now")
                self._down_until = time.monotonic() + RETRY_STORAGE_SECONDS
        allowed = self._memory.hit(item, *ids)
        stats = self._memory.get_window_stats(item, *ids)
        return allowed, stats.remaining, max(0.0, stats.reset_time - time.time())

    def reset(self) -> None:
        """Forget every count (tests use this between cases)."""
        self._memory = MovingWindowRateLimiter(MemoryStorage())
        if self._primary is not None:
            with contextlib.suppress(Exception):  # nothing to reset if Redis is down
                self._primary.storage.reset()
        self._down_until = 0.0


limiter = RateLimiter(settings.rate_limit_storage_uri or settings.redis_url)


def rate_limit(
    limit: Callable[[str], str],
    key: Callable[[Request], str] = caller_key,
    scope: str | None = None,
) -> Any:
    """A dependency that enforces `limit(caller_key)` per caller and endpoint.

    `limit` is a function, not a string, so it can depend on the caller (the
    checkout service gets more than a person) and settings changes apply at once.
    `scope` names the counter; by default each endpoint has its own.
    """

    def check(request: Request, response: Response) -> None:
        if not settings.rate_limit_enabled:
            return
        who = key(request)
        item = parse(limit(who))
        endpoint = request.scope.get("endpoint")
        name = scope or str(getattr(endpoint, "__name__", request.url.path))
        allowed, remaining, reset_in = limiter.hit(item, name, who)
        headers = {
            "X-RateLimit-Limit": str(item.amount),
            "X-RateLimit-Remaining": str(remaining),
        }
        if not allowed:
            headers["Retry-After"] = str(max(1, math.ceil(reset_in)))
            log.warning("rate limited", extra={"limit": str(item), "endpoint": name})
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"Too many requests: the limit is {item}. Wait a moment and try again.",
                headers=headers,
            )
        response.headers.update(headers)

    return Depends(check)


def _default(_: str) -> str:
    return settings.rate_limit_default


def _login(_: str) -> str:
    return settings.rate_limit_login


def _score(key: str) -> str:
    """The checkout service gets a high limit, people (and unknown callers) a low one."""
    if key.startswith("service:"):
        return settings.rate_limit_score_service
    return settings.rate_limit_score_user


DefaultLimit = rate_limit(_default)
LoginLimit = rate_limit(_login, key=ip_key, scope="login")
ScoreLimit = rate_limit(_score, scope="score")
