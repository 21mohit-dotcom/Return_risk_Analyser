"""Passwords and login tokens.

Passwords: never stored as plain text. We store a *hash* made with Argon2, a
deliberately slow algorithm, so a stolen database cannot be turned back into
passwords quickly. Checking a login hashes the typed password the same way and
compares.

Tokens (JWT, "JSON Web Token"): after a successful login the API hands back a
signed token such as `eyJhbGciOi...`. It holds the user's id, role and an expiry
time, plus a signature made with `JWT_SECRET`. The dashboard sends it on every
request in the header `Authorization: Bearer <token>`. The API checks the
signature instead of looking up a session in the database, which keeps each
request fast and the API stateless (any replica can check any token).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

_password_hash = PasswordHash.recommended()  # Argon2id with safe default settings


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return _password_hash.verify(password, hashed)


def create_access_token(user_id: int, role: str, minutes: int | None = None) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(user_id),  # "subject": who the token is about
        "role": role,
        "iat": now,  # issued at
        "exp": now + timedelta(minutes=minutes or settings.access_token_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Return the token's payload. Raises jwt.InvalidTokenError if forged or expired."""
    payload: dict[str, Any] = jwt.decode(
        token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
    )
    return payload
