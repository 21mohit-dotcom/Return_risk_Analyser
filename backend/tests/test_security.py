from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import DEV_JWT_SECRET, Settings, settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_round_trip() -> None:
    hashed = hash_password("correct horse")
    assert hashed != "correct horse"
    assert verify_password("correct horse", hashed)
    assert not verify_password("wrong", hashed)


def test_token_round_trip() -> None:
    payload = decode_access_token(create_access_token(7, "analyst"))
    assert payload["sub"] == "7" and payload["role"] == "analyst"


def test_expired_or_forged_tokens_are_rejected() -> None:
    expired = jwt.encode(
        {"sub": "1", "exp": datetime.now(UTC) - timedelta(minutes=1)},
        settings.jwt_secret,
        algorithm="HS256",
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(expired)
    forged = jwt.encode({"sub": "1"}, "someone-elses-secret-0123456789abcdef", algorithm="HS256")
    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(forged)


def test_production_refuses_the_dev_secret() -> None:
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(environment="production", jwt_secret=DEV_JWT_SECRET)
    assert Settings(environment="production", jwt_secret="x" * 48).environment == "production"
