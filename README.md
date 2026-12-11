# ReturnGuard

**Real-time return-fraud risk scoring for e-commerce.** ReturnGuard scores every
return request from 0 to 100 for abuse risk, explains *why* with the top reasons,
and gives fraud analysts a ranked review queue.

> Status: **Phase 5 (deploy and CI/CD)**. Hosting: API on Render, dashboard on Vercel,
> Postgres on Neon, Redis on Upstash, deploys by GitHub Actions after CI passes.
> How to put it online: [docs/deploy.md](docs/deploy.md).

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

- http://localhost:5173 (the analyst dashboard, Phase 4)
- http://localhost:8000/docs (interactive API docs)
- http://localhost:8000/api/v1/health (liveness)
- http://localhost:8000/api/v1/health/ready (checks Postgres and Redis, and says whether the model or the rule fallback is scoring)

### Fill it with data and a trained model (one command, works on Windows)

With the stack running, in a second terminal (PowerShell is fine, no `make` needed):

```bash
docker compose --profile setup run --rm setup   # download data, train model, fill DB (about 10 min the first time)
docker compose restart api                      # the API loads the new model at startup
```

Then open http://localhost:8000/docs, click **Authorize** and log in as
`analyst@returnguard.dev` / `analyst-demo-pass` (admin: `admin@returnguard.dev` /
`admin-demo-pass`; local demo only). Running setup again skips finished steps;
add `-e RETRAIN=1` to train again, and `-e TRIALS=40` to reproduce
`docs/results/model_comparison.md` exactly (slower). If you have `uv` and `make`,
`make data train demo` does the same without Docker.

For backend development without Docker, see [backend/README.md](backend/README.md).

## Phase 3: the scoring API

`POST /api/v1/score/return` scores a return the moment a customer asks for it:

```json
{"customer_id": 9274, "order_id": "329dc72939ca5ca51023e9e8b2d4ca78", "reason": "changed_mind",
 "reason_text": "dont want", "requested_at": "2018-08-30T10:00:00Z"}
```

```json
{"return_id": 9535, "score": 78, "fraud_probability": 0.3887, "band": "high",
 "action": "hold_for_review", "scorer": "model", "model_version": "catboost-2026-12-06-eb226c6a",
 "reasons": ["returned 0 days after delivery", "reason text is vague",
             "first order came 43 days after signing up"], "review_case_id": 377, "latency_ms": 74.1}
```

- **No training/serving skew:** the API builds features by calling the same
  `build_model_frame` that built the training data, on one customer's history. A
  test checks every feature matches training exactly.
- **Never down because of the model:** if the model file is missing or crashes,
  the rule baseline scores instead, and every response says which one did.
- **Redis cache** of customer history (10 minutes, dropped when a new return arrives).
- **Human in the loop:** high-risk returns open review cases; analyst verdicts
  are exported as new training labels.
- **JWT auth with roles** (analysts cannot edit rules), API keys for the checkout
  service, `Idempotency-Key` so a retried request is never scored twice, JSON logs
  with a request id.
- **Latency:** p50 about 73 ms, p95 about 100 ms on one worker
  ([`docs/results/api_latency.md`](docs/results/api_latency.md)).

Endpoint list: [`backend/README.md`](backend/README.md). Full spec:
[`docs/api/openapi.json`](docs/api/openapi.json).

## Repository layout

```
backend/    FastAPI service, SQLAlchemy models, Alembic migrations, tests
frontend/   React + TypeScript analyst dashboard (Phase 4)
ml/         Data download and simulator, features, rule baseline, models
loadtest/   Locust load test (Phase 6)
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

## Phase 4: the analyst dashboard

![Review queue with a held return open in the side drawer](docs/images/dashboard-review-queue.png)

http://localhost:5173 (starts with `docker compose up`). An analyst logs in, sees
held returns riskiest first, opens one in a side drawer to read *why* it was
held (the SHAP reasons, the return's facts and every model input), and marks it
**fraud** (refuse the refund) or **legit** (approve it). Each decision becomes a
training label for the Phase 6 retraining job. Other screens: customers (search,
history, score trend, CSV export of high-risk customers), analytics (each chart
answers one question), fallback rules (admins can edit weights) and a "try a
score" form that calls the live scoring API.

**Built for working through hundreds of cases, not paging through them:** the
queue shows 50 rows at a time (25/50/100), and one click on a category, stated
reason or score range chip narrows it, with a count on every chip. Search by
customer name or id, date range, sort by score, refund or date, and everything
lives in the URL. Keyboard: `j`/`k` move, `Enter` opens, `n`/`p` next or previous
case inside the drawer, `f`/`l` decide, `/` searches. With "auto-next" on, a
decision opens the next case straight away.

**Pattern charts:** a category x stated reason heatmap (hold rate), score
distribution, how fast returns are requested after delivery, hold rate by reason,
and each category's trend in small multiples.

**Model comparison:** every model from the Phase 2 race is saved to
`models/compare/`. The case drawer and the scoring sandbox show each model's fraud
probability side by side with its own threshold. Only the production model
decides; the others are a second opinion.

![Admin console: system health, backlog, decisions per day and team activity](docs/images/dashboard-admin-console.png)

![Model page: registry strip and the threshold and cost tab](docs/images/dashboard-model-selection.png)

**Model performance** (`/model`): the production model's registry details and its
training run's evaluation, read from `models/evaluation_report.json`. Tabs:
overview (holdout metrics, PR curves, confusion matrix), candidates (leaderboard
with bootstrap intervals), threshold and cost, calibration, features (SHAP
importance and effects, baseline coefficients, recall by fraud pattern), data and
drift (time split, feature stability, ablations), training runs (Optuna history,
hyperparameter importance, selected settings).
How each part works, with interview answers:
[`docs/learning/model-selection.md`](docs/learning/model-selection.md).

![Model page: retraining tab, champion vs challenger on the holdout](docs/images/dashboard-model-retraining.png)

**Feedback loop** (`/model?tab=retraining`): every analyst verdict becomes a
training label. The `retrain` job refits the production model's family and
settings on those labels, scores the new model (challenger) and the live one
(champion) on a fixed holdout of recent customers, and promotes the challenger only
if holdout PR-AUC does not drop by more than 0.005 and holdout cost does not rise.
The replaced model is archived; the API loads a promoted model on its next request.

```powershell
docker compose run --rm retrain python -m app.jobs.demo_reviews --cases 300   # demo verdicts
docker compose run --rm retrain                                               # retrain + gate
```

How it works, with interview answers:
[`docs/learning/feedback-loop.md`](docs/learning/feedback-loop.md).

**Admins get their own console** (dark header, ADMIN badge): API and database
health, live p50/p95 latency, the open backlog, decisions per day, what each
analyst decided, the fallback rules and model versions, and a labels CSV export.
Analysts land straight on the review queue.

React 19 + TypeScript + Vite, TanStack Query for server data, Tailwind CSS v4,
Recharts. Design decisions and the AI-look self-check: [`frontend/DESIGN.md`](frontend/DESIGN.md).
Beginner walkthrough: [`docs/learning/phase-4-dashboard.md`](docs/learning/phase-4-dashboard.md).

## Phase 6: monitoring, rate limiting and load testing

![Health page: API health and model drift in plain language](docs/images/dashboard-health.png)

- **Metrics**: `GET /metrics` in Prometheus format: requests, errors and latency
  per endpoint (route templates, so no label explosion), 429s, scores by band,
  live model, drift. Optional Prometheus + Grafana with a ready dashboard and 5 alert
  rules: `docker compose --profile monitoring up -d prometheus grafana`
  (Grafana on http://localhost:3000, admin / admin).
- **Health page** (`/health`, analysts and admins): is the API working (errors,
  refused requests, p50/p95, requests per minute, busiest endpoints, scoring in the
  last 24 hours), and is the model still seeing the same kind of returns (PSI drift
  of the score and every model input, reference period vs latest returns).
- **Rate limiting**: per caller (API key, user or IP) in a Redis moving window,
  429 with `Retry-After`; login 10/min per IP, scoring 3000/min for the checkout
  service and 60/min for people, 300/min elsewhere; falls back to memory if Redis
  is down.
- **Load test**: Locust (`loadtest/`), checkout traffic plus analysts. Results:
  [`docs/results/load_test.md`](docs/results/load_test.md).

Beginner guide with interview answers:
[`docs/learning/phase-6-monitoring.md`](docs/learning/phase-6-monitoring.md).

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
