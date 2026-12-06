# ReturnGuard backend

FastAPI service that scores return requests for fraud risk in real time, and
serves the analyst dashboard (review queue, customers, returns, analytics, rules).

```bash
uv sync                                  # install deps into .venv (includes ../ml as a library)
cp .env.example .env                     # local settings
uv run alembic upgrade head              # create tables
uv run uvicorn app.main:app --reload     # http://localhost:8000/docs
uv run pytest                            # tests (integration ones need db + redis)
```

Warning: the integration tests load a small fake dataset into the database they
point at. Run `make demo` afterwards to get the real demo data back.

## Layout

```
app/api/        routes (one file per area) and shared dependencies (auth, db, scorer)
app/core/       settings, JSON logging with request ids, passwords and tokens
app/db/         engine, base model, CSV seed loader
app/models/     SQLAlchemy tables
app/schemas/    Pydantic request and response shapes (they define the OpenAPI docs)
app/services/   business logic: scoring, review, customers, analytics
app/ml/         model loading + fallback, customer history, Redis cache, features
app/jobs/       command-line jobs: batch scoring, creating users
scripts/        latency benchmark, OpenAPI export
alembic/        migrations
tests/          unit + integration tests, a fake dataset factory
```

## Endpoints (all under `/api/v1`)

| Method and path | Who | Purpose |
|---|---|---|
| `POST /auth/login`, `GET /auth/me` | anyone | JWT login (OAuth2 password form) |
| `POST /score/return` | API key or login | Real-time score, band, action, top 3 reasons. `Idempotency-Key` header, `?dry_run=true` |
| `GET /customers`, `GET /customers/{id}` | analyst | Filtered, sorted, paginated list; profile with history and flags |
| `GET /returns`, `GET /returns/{id}` | analyst | Return lookup with every score and the features used |
| `GET /review-queue`, `GET /review-cases/{id}` | analyst | Held returns, riskiest first |
| `POST /review-cases/{id}/decision` | analyst | fraud or legit; updates the return |
| `GET /review-cases/labels` | analyst | Analyst verdicts as training labels (for Phase 6 retraining) |
| `GET /analytics/summary`, `/trends`, `/categories` | analyst | Overview numbers and charts |
| `GET /rules`, `PUT /rules/{id}` | read: analyst, edit: admin | Rule fallback weights |
| `GET /export/flagged.csv` | analyst | High-risk customers as CSV |
| `GET /health`, `GET /health/ready` | anyone | Liveness, readiness (+ which scorer is live) |

The full spec is in [`docs/api/openapi.json`](../docs/api/openapi.json)
(regenerate with `uv run python -m scripts.export_openapi`).
