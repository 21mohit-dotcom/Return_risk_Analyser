# ReturnGuard

**Real-time return-fraud risk scoring for e-commerce.** ReturnGuard scores every
return request from 0 to 100 for abuse risk, explains *why* with the top reasons,
and gives fraud analysts a ranked review queue.

> Status: **Phase 2 (fraud model)**. Live demo and architecture diagram arrive in later phases.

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
| ML | PR-AUC, recall at 80% precision, precision in the top 5% of scores (never accuracy: with ~11% fraud, "never fraud" is 89% accurate) |
| Business | Simulated R$ refund loss prevented per 10,000 returns vs. the rule-based baseline; false-positive rate on honest customers |
| System | p95 scoring latency < 100 ms, requests/second under load, test coverage > 80% |
| Analyst | Share of high-risk cases confirmed as fraud after review |

## Tech stack

FastAPI · PostgreSQL · SQLAlchemy 2 · Alembic · Redis · CatBoost · LightGBM · XGBoost · SHAP · MLflow ·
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
ml/         Data download and simulator, features, rule baseline, models
data/       Downloaded and generated data (not committed)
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

ReturnGuard is built on the real [Olist Brazilian e-commerce dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
(about 99,000 orders, 2017 to 2018): its orders, products, prices, sellers,
delivery dates and reviews are real. Olist has almost no repeat customers and no
returns, and no public dataset has labelled return fraud, so the customer base,
returns and fraud patterns (wardrobing, item swap, refund-not-returned) are
**simulated on top**, seeded and grounded in each order's real review and
delivery. Simulated labels live in clearly marked `sim_*` tables. Details:
[`ml/README.md`](ml/README.md).

## Phase 1 results: rule baseline

The rule scorer is the baseline the Phase 2 model must beat. On the last three
months of returns (test period), it reaches PR-AUC 0.36 and holds about 10% of
fraud refund value in the High band. Full table:
[`docs/results/rule_baseline.md`](docs/results/rule_baseline.md).

## Phase 2 results: the model

Four well-known model families raced on the same features, time folds and
Optuna budget (40 trials each). The winner was picked on validation months only,
then everything was tested once on the same last three months. Full report:
[`docs/results/model_comparison.md`](docs/results/model_comparison.md).

| Model | Tuning score | Test PR-AUC | Fraud caught at its threshold | Total cost (R$) |
|---|---|---|---|---|
| Rule baseline (Medium + High) | n/a | 0.36 | 35% | 25,135 |
| Logistic regression | n/a | 0.62 | 75% | 14,141 |
| Random Forest | 0.703 | 0.68 | 79% | 12,454 |
| LightGBM | 0.713 | 0.70 | 83% | 11,126 |
| XGBoost | 0.716 | 0.70 | 83% | 10,775 |
| **CatBoost (winner, saved)** | **0.721** | **0.70** | 82% | 11,568 |

The three boosting models are statistically tied on the test months (their
confidence intervals overlap almost completely); CatBoost won on the tuning
score, which is the only fair way to choose. Every held return comes with its
top three reasons (SHAP), for example: "first order came 9 days after signing
up; returned 1 day after delivery; reason text is vague".
