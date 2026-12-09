"""Shared FastAPI dependencies: database session, scorer, cache, and who is calling.

A *dependency* is a function FastAPI runs before an endpoint, passing its result in.
`user: CurrentUser` on an endpoint means "run current_user() first; if it raises
401, the endpoint never runs". That keeps auth checks out of every endpoint body.
"""

from __future__ import annotations

import hmac
import threading
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import APIKeyHeader, OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import decode_access_token
from app.db.session import get_db
from app.ml.cache import HistoryCache
from app.ml.compare import ModelComparison
from app.ml.scorer import ReturnScorer
from app.models import User

DbSession = Annotated[Session, Depends(get_db)]

# These two objects also make the "Authorize" button appear in /docs.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


_reload_lock = threading.Lock()


def get_scorer(request: Request) -> ReturnScorer:
    """The scorer loaded at startup, or a fresh one if the model file was replaced
    (a retraining run promoted a new model). Checking costs one stat() call."""
    scorer: ReturnScorer = request.app.state.scorer
    if scorer.is_stale() and scorer.source is not None:
        with _reload_lock:
            current: ReturnScorer = request.app.state.scorer
            if current is scorer:  # another request may have reloaded it already
                request.app.state.scorer = ReturnScorer.from_path(
                    scorer.source, scorer.medium_ratio
                )
        scorer = request.app.state.scorer
    return scorer


def get_cache(request: Request) -> HistoryCache:
    cache: HistoryCache = request.app.state.history_cache
    return cache


def get_comparison(request: Request) -> ModelComparison:
    comparison: ModelComparison = request.app.state.comparison
    return comparison


Scorer = Annotated[ReturnScorer, Depends(get_scorer)]
Comparison = Annotated[ModelComparison, Depends(get_comparison)]
Cache = Annotated[HistoryCache, Depends(get_cache)]

_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not logged in, or the token has expired.",
    headers={"WWW-Authenticate": "Bearer"},
)


def _user_from_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise _UNAUTHORIZED from None
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _UNAUTHORIZED
    return user


def current_user(db: DbSession, token: Annotated[str | None, Depends(oauth2_scheme)]) -> User:
    user = _user_from_token(db, token)
    if user is None:
        raise _UNAUTHORIZED
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_admin(user: CurrentUser) -> User:
    """Role-based access: only admins pass (analysts cannot edit fraud rules)."""
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admins only.")
    return user


AdminUser = Annotated[User, Depends(require_admin)]


def _valid_api_key(key: str | None) -> bool:
    # compare_digest takes the same time whether the first or last character differs,
    # so an attacker cannot guess a key one character at a time by timing responses.
    return bool(key) and any(
        hmac.compare_digest(key.encode(), k.encode())  # type: ignore[union-attr]
        for k in settings.service_api_keys
    )


def scoring_caller(
    db: DbSession,
    token: Annotated[str | None, Depends(oauth2_scheme)],
    api_key: Annotated[str | None, Depends(api_key_header)],
) -> str:
    """POST /score/return accepts the checkout service (X-API-Key) or a logged-in user
    (the dashboard's "simulate a return" panel). Returns who called, for the logs."""
    if _valid_api_key(api_key):
        return "service"
    user = _user_from_token(db, token)
    if user is None:
        raise _UNAUTHORIZED
    return f"user:{user.id}"
