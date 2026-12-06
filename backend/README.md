# ReturnGuard backend

FastAPI service that will score return requests for fraud risk.

```bash
uv sync                                  # install deps into .venv
cp .env.example .env                     # local settings
uv run alembic upgrade head              # create tables
uv run uvicorn app.main:app --reload     # http://localhost:8000/docs
uv run pytest                            # tests (integration ones need db + redis)
```

Layout: `app/api` routes · `app/core` config and logging · `app/db` engine and
base model · `app/models` SQLAlchemy tables · `alembic/` migrations · `tests/`.
