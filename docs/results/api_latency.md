# Phase 3 results: scoring API latency

Measured with `make bench` (`backend/scripts/bench_score.py`) against the full
local dataset (17,697 customers, 99,092 orders, 9,534 returns) and the saved
CatBoost model, on a 4 vCPU cloud VM (Intel Xeon 2.3 GHz) that also ran Postgres,
Redis and the load generator. Each request is a different, random, real order
item, so about half the requests miss the Redis cache.

Target from the roadmap: **p95 under 100 ms** for `POST /score/return`.

| Setup | Requests | Throughput | p50 | p95 | p99 |
|---|---|---|---|---|---|
| 1 worker, 1 client, dry run | 500 | 12.7 req/s | 72 ms | 106 ms | 138 ms |
| 1 worker, 1 client, dry run (2nd run) | 500 | 12.8 req/s | 74 ms | 98 ms | 120 ms |
| 1 worker, 1 client, **saving** returns | 300 | 12.1 req/s | 76 ms | 110 ms | 183 ms |
| 1 worker, 4 clients | 300 | 15.4 req/s | 246 ms | 399 ms | 509 ms |
| 4 workers, 4 clients | 400 | 32.2 req/s | 115 ms | 202 ms | 262 ms |

## Where the time goes (one request, warm)

| Step | Time |
|---|---|
| Read history from Postgres (cache miss) | about 8 ms (about 1 ms from Redis) |
| Build features with the training code (`build_model_frame`) | about 24 ms |
| Model probability (CatBoost + calibration) | about 4 ms |
| Exact SHAP values for the 3 reasons | about 23 ms |
| Validation queries, saving the return, score and case | about 5 to 10 ms |

## What this tells us

- **p95 is right at the 100 ms target** on one worker. Scoring is CPU-bound
  Python, so one process handles about 13 requests a second; more requests at
  once only queue up (the 4-client row). The fix is more worker processes
  (`uvicorn --workers N`, or more containers), which roughly doubled throughput
  here even with the database on the same 4 CPUs.
- The two biggest costs are the price of guaranteed correctness: features come
  from the exact training code (no training/serving skew), and the reasons are
  exact SHAP values. Phase 6 options, each measured before adopting: a
  vectorised single-customer feature path checked against the same parity test,
  and CatBoost's approximate SHAP (4x faster, slightly different reasons).
- Locust load tests at 50 users come in Phase 6 (roadmap).
