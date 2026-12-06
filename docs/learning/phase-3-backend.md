# Phase 3 learning guide: the scoring API

This guide explains what Phase 3 built, why each piece is there, and how to talk
about it in an interview. Read it with `backend/app/` open next to it.

---

## 1. The big picture

Phase 2 gave us a model file. A model file alone helps nobody: the shop's
checkout needs to *ask* "is this return risky?" and get an answer in a fraction
of a second. Phase 3 wraps the model in a web API.

```
Checkout service / dashboard
        │  POST /api/v1/score/return   (JSON: customer, order, reason, text)
        ▼
┌──────────────────────────── FastAPI ─────────────────────────────┐
│ 1. Pydantic checks the JSON          (bad input -> 422 error)    │
│ 2. Auth: API key or login token      (no proof -> 401)           │
│ 3. Was this Idempotency-Key seen?    (yes -> replay old answer)  │
│ 4. Database checks: item exists, delivered, not returned yet     │
│ 5. Customer history: Redis ──miss──► Postgres ──► save in Redis  │
│ 6. Features: the SAME code that built the training data          │
│ 7. Model (CatBoost) ──fails?──► rule baseline (fallback)         │
│ 8. Save: return + risk score (+ review case if high)             │
└──────────────────────────────────────────────────────────────────┘
        │  {"score": 78, "band": "high", "action": "hold_for_review",
        ▼   "reasons": [...], "scorer": "model", ...}
Analyst dashboard (Phase 4): review queue ─► decision ─► new training label
```

Where the code lives (the layout a real team would use):

| Folder | Job | Example |
|---|---|---|
| `app/api/` | HTTP only: URLs, status codes, who may call | `routes/score.py` |
| `app/schemas/` | Shape of requests and responses (Pydantic) | `schemas/score.py` |
| `app/services/` | Business rules, no HTTP | `services/scoring.py` |
| `app/models/` | Database tables (SQLAlchemy) | `models/scoring.py` |
| `app/ml/` | Model loading, history, cache, features | `ml/scorer.py` |
| `app/core/` | Settings, logging, passwords and tokens | `core/security.py` |
| `app/jobs/` | Commands you run by hand or on a schedule | `jobs/score_returns.py` |

Why split it like this? Each layer can change without breaking the others, and
each can be tested alone. The batch job (`jobs/score_returns.py`) reuses the
same services as the API without any web server.

## 2. FastAPI in five ideas

1. **A route is a function.** `@router.post("/return")` above a function makes
   it answer `POST /api/v1/score/return`.
2. **Type hints are the contract.** `body: ScoreRequest` makes FastAPI read the
   JSON, check every field, and reply `422` with a clear message if something is
   wrong, before our code runs.
3. **Dependencies.** `db: DbSession` or `user: CurrentUser` means "run this
   helper first and give me its result". Auth lives in one place
   (`api/deps.py`), not copied into every route.
4. **Free documentation.** The same type hints produce the OpenAPI spec, drawn
   at `/docs`. We also save it to `docs/api/openapi.json`; a test fails if it is
   out of date, and Phase 4 generates TypeScript types from it.
5. **Lifespan.** Code that runs once at startup (`main.py`): load the model and
   connect to Redis there, not on every request. Loading takes about a second;
   scoring takes milliseconds.

## 3. The most important idea: no training/serving skew

**Skew** means the live system computes a feature slightly differently from
training. Example: training counts "returns in the last 30 days" with `<`, the
API with `<=`. Nothing crashes. The model just gets numbers it never saw, and
quietly makes worse decisions. It is one of the most common real ML bugs.

How we prevent it: the API does **not** re-write the feature formulas. It
fetches one customer's raw rows from Postgres in exactly the CSV column shapes
(`app/ml/history.py`), adds the new return, and calls the training function
`build_model_frame` (`app/ml/features.py`). Same code, so same numbers.

And we prove it: `tests/test_features_parity.py` takes stored returns, builds
their features the API's way and the training way, and checks all 37 features
are equal. That test already caught a real bug while building this phase (dates
arrived in two text formats and broke parsing).

Interview line: *"I reused the training feature code at serving time and wrote a
parity test that compares serving and training features for the same return."*

## 4. Why we cache history, not features

The roadmap first suggested a `customer_features` table holding every model
feature. But many features depend on the exact moment of the return ("returns in
the last 7 days", "days since last return"). A stored row would be stale.

So we cache the customer's **raw history** in Redis for 10 minutes and compute
features fresh each time. The `customer_features` table still exists, as a
summary for the customer list page (return ratio, latest score), refreshed by
one SQL "upsert" (`services/customer_features.py`).

Cache rules (`app/ml/cache.py`):

- **TTL** (time to live): every key expires after 10 minutes by itself.
- **Invalidation:** when we save a new return for a customer, we delete their
  key at once, so the next score sees it.
- **Fail open:** if Redis is down, we log a warning and read Postgres. The cache
  makes us faster; it must never make us unavailable. (We also turned off
  redis-py's built-in retries, which would otherwise wait about 4 seconds.)

## 5. The fallback: rules when the model fails

`app/ml/scorer.py` tries the model; if the file is missing or the library
throws, it scores with the Phase 1 rule baseline instead. A fraud check must
never block every refund because of a bad deploy.

Two details that matter in interviews:

- **Make the fallback visible.** Every response has `scorer: "model"` or
  `"rules"`, the `X-Scored-By` header says it too, `/health/ready` reports it,
  and `/analytics/summary` shows `rules_fallback_share`. Silent fallbacks hide
  outages for weeks.
- **Admins tune the fallback.** Rule *conditions* live in code; their *weights*
  and on/off switches live in the `rules` table, editable through
  `PUT /rules/{id}` by admins only.

## 6. From probability to score and action

The model gives a calibrated probability (0.39 means "about 39% of returns like
this are fraud"). Phase 2 chose the cost-optimal hold threshold, about 0.20.
People prefer a 0 to 100 score with fixed bands, so `probability_to_score`
stretches each range onto its band:

| Probability | Score | Band | Action |
|---|---|---|---|
| below 0.10 (half the threshold) | 0 to 40 | low | auto-approve, instant refund |
| 0.10 to 0.20 | 41 to 70 | medium | refund after warehouse inspection |
| 0.20 and above | 71 to 100 | high | hold, open a review case |

The score keeps the order of probabilities, and "score above 70" means exactly
"the money-optimal rule says hold". The raw probability is returned too.

## 7. Auth: who is calling?

- **Passwords** are stored as Argon2 hashes (`core/security.py`). A hash cannot
  be turned back into the password; logging in hashes what you typed and
  compares.
- **JWT** (JSON Web Token): after login the API returns a signed token holding
  the user id, role and expiry. The dashboard sends it as
  `Authorization: Bearer <token>`. The API checks the signature with
  `JWT_SECRET`, with no session lookup, so any server copy can check any token.
  Production refuses to start with the dev secret (a test checks it).
- **Roles:** analysts read and decide cases; only admins edit rules (`403`
  otherwise). This is called role-based access control (RBAC).
- **API keys** for machines: the checkout service sends `X-API-Key`. Keys are
  compared with `hmac.compare_digest`, which takes the same time however many
  characters match, so attackers cannot guess a key by timing.
- Login says "wrong email or password" in both cases, so it cannot be used to
  discover which emails have accounts.

## 8. Idempotency: retries must not double-score

Networks fail. If the checkout sends a request, the API saves the return, and
the reply is lost, the checkout retries. Without protection the same return
would be saved twice. The fix: the caller sends an `Idempotency-Key` header (any
unique string). We store it with the score (unique column). Same key again: we
return the first answer with `Idempotent-Replayed: true`. If two identical
requests race, the database's unique constraint stops the second insert, and we
answer with the first one's result.

## 9. Database work in this phase

One Alembic migration adds `users`, `risk_scores`, `review_cases`, `rules` and
`customer_features`, lets a return exist before inspection (new returns have no
inspection result yet), adds `returns.status`, and loads the default rule
weights. It has a working downgrade, and CI runs `downgrade base` then
`upgrade head` plus `alembic check` (models and migrations agree).

Worth knowing:

- **JSONB** columns store the reasons and the exact features each score used:
  an audit trail ("why was this held?") and future training rows.
- **Indexes:** `risk_scores(score)` serves "riskiest first" (Postgres can walk a
  normal index backwards for `DESC`, so no special DESC index is needed);
  `risk_scores(customer_id, scored_at)` serves score history;
  `review_cases(status)` serves the open queue.
- **`SELECT ... FOR UPDATE`** when deciding a case locks the row, so two
  analysts clicking at the same second cannot both decide it.
- **A bug we found:** the seed loader inserts its own ids, so Postgres's id
  counters stayed at 1 and the first API insert crashed. The seed now moves the
  counters (`setval`) past the largest id.

## 10. Human in the loop

High-risk returns open a review case. An analyst decides `fraud` (refund
refused, return `rejected`) or `legit` (return `approved`). Each verdict is a new
real label: `GET /review-cases/labels` exports them for Phase 6 retraining, and
`/analytics/summary` shows `review_precision` (share of held returns analysts
confirmed as fraud), one of the project's success metrics.

## 11. Observability basics

- Every request gets an id (`X-Request-ID`, or a new one), stored in a context
  variable so every log line of that request carries it.
- Logs are JSON lines with fields (`path`, `status`, `duration_ms`,
  `score`, `scorer`), easy to filter in any log tool.
- `Server-Timing` header shows server time in the browser's dev tools.
- Prometheus `/metrics`, Sentry and rate limiting come in Phase 6.

## 12. Latency: measure, don't guess

`make bench` sends hundreds of real requests and reports p50/p95/p99
(percentiles: p95 = 95% of requests were faster than this). Results in
`docs/results/api_latency.md`: **p50 about 73 ms, p95 about 100 ms** on one
worker. The biggest costs are building features with the training code (about
24 ms) and exact SHAP reasons (about 23 ms): the price of correctness, with
measured options for Phase 6. Scoring is CPU-bound, so throughput scales with
worker processes, not threads (Python's GIL lets one thread run Python at a time).

## 13. Testing

49 tests, 93% coverage:

- **Unit** (no database): score mapping, fallback when the model is missing or
  crashes, cache with fake Redis and with Redis down, passwords and tokens,
  feature parity from in-memory rows.
- **Integration** (real Postgres, small fake dataset from `tests/factory.py`, a
  tiny real CatBoost model trained in a second): every endpoint, auth failures,
  idempotency, conflicts, the review loop, admin-only rules, the batch job,
  parity from Postgres.

Note: integration tests reload the fake dataset into the database. Run
`make demo` afterwards to get the real demo data back.

## 14. Run it yourself (Windows: Git Bash, or PowerShell without `make`)

```bash
docker compose up -d db redis                 # Postgres and Redis
cd backend && uv sync && uv run alembic upgrade head && cd ..
make demo                                     # seed + demo users + batch-score 2018-06+
cd backend && uv run uvicorn app.main:app --reload
# open http://localhost:8000/docs, click Authorize: analyst@returnguard.dev / analyst-demo-pass
# try POST /api/v1/score/return with ?dry_run=true and the example body
make bench                                    # in a second terminal: latency numbers
```

## 15. Exercises

1. Stop Redis (`docker compose stop redis`) and score a return. What changes in
   the logs? In the response?
2. Rename `models/returnguard_model.joblib` and restart. What does
   `/health/ready` say? Score the same return: compare the reasons.
3. As admin, set the `vague_reason` rule weight to 40, then repeat exercise 2.
4. Send the same request twice with one `Idempotency-Key`, then without it.
   Explain both responses.
5. Add a filter `?state=SP` to `GET /customers`: schema, service, route, test.

## 16. Interview questions you can now answer

- *How do you serve an ML model behind an API?* Load once at startup, validate
  input with Pydantic, compute features with the training code, return the
  score with reasons and the model version.
- *What is training/serving skew and how did you prevent it?* Section 3.
- *What happens if the model fails?* Rule fallback, made visible (section 5).
- *Why cache in Redis, and what goes wrong with caches?* Staleness: TTL plus
  invalidation; and failing open when Redis is down (section 4).
- *What is idempotency? Why does a payments-like API need it?* Section 8.
- *JWT vs sessions?* Stateless signed tokens; any replica can verify; the
  trade-off is that revoking before expiry needs extra work (short expiry, or a
  deny list).
- *How would you scale to 10,000 requests per second?* More API replicas behind
  a load balancer; precomputed/streamed features (a feature store) so scoring
  does fewer queries; a faster explainer or reasons only for held returns; read
  replicas for the dashboard queries; batch the model calls.
- *How do analyst decisions improve the model?* They become labels exported for
  retraining (Phase 6), and review precision is tracked as a metric.
