# ReturnGuard

**Real-time return-fraud risk scoring for e-commerce.** ReturnGuard scores every
return request from 0 to 100 for abuse risk, explains *why* with the top reasons,
and gives fraud analysts a ranked review queue.

> Status: **Phase 0 (foundations)**, live demo, results and architecture diagram arrive in later phases.

## The problem

Return abuse (wardrobing, empty-box returns, item swaps, refunds on items that
never come back) costs marketplaces refunds, reverse-logistics fees and analyst
time. Blocking too many returns hurts honest customers, so the system has to
trade fraud caught against customer friction.

| Score | Band | Action |
|---|---|---|
| 0 to 40 | Low | Auto-approve, instant refund |
| 41 to 70 | Medium | Approve, refund after warehouse inspection |
| 71 to 100 | High | Hold and send to the analyst review queue |

## How success is measured

| Area | Metric |
|---|---|
| ML | PR-AUC, recall at 80% precision, precision in the top 5% of scores (never accuracy: with ~5% fraud, "never fraud" is 95% accurate) |
| Business | Simulated ₹ refund loss prevented per 10,000 returns vs. the rule-based baseline; false-positive rate on honest customers |
| System | p95 scoring latency < 100 ms, requests/second under load, test coverage > 80% |
| Analyst | Share of high-risk cases confirmed as fraud after review |

## Tech stack

FastAPI · PostgreSQL · SQLAlchemy 2 · Alembic · Redis · LightGBM · SHAP · MLflow ·
React + TypeScript · Docker Compose · GitHub Actions · Render · Vercel

## Run it locally

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bash
docker compose up --build
```

Then open:

- http://localhost:8000/docs (interactive API docs)
- http://localhost:8000/api/v1/health (liveness)
- http://localhost:8000/api/v1/health/ready (checks Postgres and Redis)

For backend development without Docker, see [backend/README.md](backend/README.md).

## Repository layout

```
backend/    FastAPI service, SQLAlchemy models, Alembic migrations, tests
frontend/   React + TypeScript analyst dashboard (Phase 4)
ml/         Features, training, evaluation, SHAP (Phase 2)
data/       Synthetic data generator (Phase 1)
docs/       Design notes and learning guides
.github/    CI workflows
```

## Roadmap

| Phase | Focus | Weeks |
|---|---|---|
| 0 | Foundations: repo, Docker Compose, FastAPI, Alembic, linting, CI | 1 |
| 1 | Synthetic data simulator and rule-based baseline | 2 to 3 |
| 2 | Model: LightGBM, calibration, SHAP, time-based validation | 4 to 5 |
| 3 | Backend API: auth, scoring endpoint, Redis cache, analytics | 6 to 7 |
| 4 | Analyst dashboard | 8 to 9 |
| 5 | Deploy and CI/CD | 10 |
| 6 | MLOps and hardening | 11 |
| 7 | Launch | 12 |

## Data disclaimer

No public dataset has labelled return fraud, so ReturnGuard uses a seeded,
synthetic dataset with planted fraud patterns. This is stated openly, and the
simulator design is documented in `data/`.
