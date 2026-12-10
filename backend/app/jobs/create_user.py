"""Create (or update) a dashboard user.

    uv run python -m app.jobs.create_user --email ana@shop.com --name "Ana" --role analyst
    uv run python -m app.jobs.create_user --demo     # two demo logins (local, or DEMO_MODE=true)

The password is asked for without showing it on screen (getpass).
"""

from __future__ import annotations

import argparse
import getpass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import User
from app.models.user import ROLES

# Shown in the README so anyone running the project locally can log in.
DEMO_USERS = [
    ("analyst@returnguard.dev", "Demo Analyst", "analyst", "analyst-demo-pass"),
    ("admin@returnguard.dev", "Demo Admin", "admin", "admin-demo-pass"),
]


def upsert_user(db: Session, email: str, full_name: str, role: str, password: str) -> User:
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    if len(password) < 8:
        raise ValueError("password must be at least 8 characters")
    email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email)
        db.add(user)
    user.full_name = full_name
    user.role = role
    user.hashed_password = hash_password(password)
    user.is_active = True
    db.commit()
    return user


def main() -> None:
    parser = argparse.ArgumentParser(description="Create or update a dashboard user.")
    parser.add_argument("--email")
    parser.add_argument("--name", default="")
    parser.add_argument("--role", choices=ROLES, default="analyst")
    parser.add_argument("--demo", action="store_true", help="create the demo users")
    args = parser.parse_args()

    with SessionLocal() as db:
        if args.demo:
            if settings.environment not in {"local", "test"} and not settings.demo_mode:
                parser.error("--demo needs ENVIRONMENT local/test, or DEMO_MODE=true")
            for email, name, role, password in DEMO_USERS:
                upsert_user(db, email, name, role, password)
                print(f"{role:<8} {email}  password: {password}")
            return
        if not args.email:
            parser.error("--email is required (or use --demo)")
        password = getpass.getpass("Password: ")
        user = upsert_user(db, args.email, args.name or args.email, args.role, password)
        print(f"saved user {user.id} ({user.role})")


if __name__ == "__main__":
    main()
