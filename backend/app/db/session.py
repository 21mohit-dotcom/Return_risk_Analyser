"""Database engine and per-request sessions.

- The *engine* owns a pool of connections and is created once per process.
- A *session* is a short-lived unit of work. FastAPI's dependency injection
  (`Depends(get_db)`) opens one per request and always closes it afterwards,
  even if the request raised an error.
"""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

# pool_pre_ping checks a connection is alive before using it. Serverless
# Postgres (Neon) closes idle connections, so this avoids random errors.
engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
