"""People who log in to the dashboard: fraud analysts and admins."""

from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin

ROLES = ("analyst", "admin")


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    # An Argon2 hash, never the password itself (see app/core/security.py).
    hashed_password: Mapped[str] = mapped_column(String(255))
    # analyst: works the review queue. admin: everything, plus editing fraud rules.
    role: Mapped[str] = mapped_column(String(16))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")
