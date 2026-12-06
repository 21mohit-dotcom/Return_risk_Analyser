"""Login: trade an email and password for a token (JWT)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.security import create_access_token, verify_password
from app.models import User
from app.schemas.auth import Token, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession) -> Token:
    """Standard OAuth2 password form: send `username` (the email) and `password`
    as form fields. The /docs "Authorize" button uses this endpoint."""
    user = db.scalar(select(User).where(User.email == form.username.lower()))
    # Same message whether the email or the password is wrong, so the endpoint
    # cannot be used to discover which emails have accounts.
    if (
        user is None
        or not user.is_active
        or not verify_password(form.password, user.hashed_password)
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password.")
    return Token(
        access_token=create_access_token(user.id, user.role),
        expires_in=settings.access_token_minutes * 60,
        role=user.role,
    )


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
