# Phase 6 results: load test (Locust)

**Setup.** `loadtest/locustfile.py` against the full local dataset (17,697
customers, 99,092 orders, 9,534 returns) and the saved CatBoost model. One 4 vCPU
cloud VM (Intel Xeon, 16 GB) ran everything: the API, Postgres, Redis, the Vite
dev server and Locust itself, so these numbers are a floor, not a ceiling.

**Traffic mix.** 80% `CheckoutService` users (a `POST /score/return` dry run every
1 to 3 s, random real order items, so about half miss the Redis cache) and 20%
`Analyst` users (log in once, then review queue, customers, analytics and the
Health page every 2 to 6 s). Each run: ramp 5 users/s, then 2 minutes. Rate
limiting was ON (default limits) in every run.

**Target** (roadmap): `POST /score/return` p95 under 100 ms at normal load, and no
errors.

## Results

`POST /score/return` (the endpoint that matters), times in ms:

| API workers | Users | Scores/s | p50 | p95 | p99 | Errors |
|---|---|---|---|---|---|---|
| 1 | 10 | 3.9 | 67 | 140 | 260 | 0 |
| 1 | 25 | 9.5 | 74 | 170 | 230 | 0 |
| 1 | 50 | 18.2 | 120 | 330 | 420 | 0 |
| 1 | 100 | 21.0 | **1,600** | **2,500** | 3,100 | 0 (7 connection resets on other endpoints) |
| 4 | 50 | 18.7 | 66 | 140 | 200 | 0 |
| 4 | 100 | 35.0 | 84 | 220 | 290 | 0 |

All endpoints together (scoring + analyst pages), 4 workers, 100 users: 39.6
requests/s, p50 80 ms, p95 210 ms, no server errors.

Rate limiter test (`PasswordGuesser`, 1 user, 30 s, wrong passwords non-stop):
137 attempts, **10 reached the password check (401), 127 were refused with 429**.
A refused login took **4 ms** (p50), a real password check about 150 ms (Argon2
hashing is slow on purpose), so the limiter also protects the CPU.

## What this tells us

1. **One worker saturates at about 20 scores a second.** From 50 to 100 users the
   throughput only grew from 18 to 21/s, while the median time jumped from 120 ms to
   1.6 s. That is the classic saturation curve: past capacity, extra requests just
   wait in a queue. At 100 users a few analyst requests were even dropped
   (connection reset) because the queue was full.
2. **More processes fix it, threads do not.** Scoring is CPU-bound Python
   (features + CatBoost + exact SHAP), and Python runs one thread at a time per
   process (the GIL). With 4 workers the same 100 users got 35 scores/s at p95 220
   ms, and 50 users were back to p95 140 ms. In production that means: run more
   containers (or `--workers`), sized from this number: about 20 scores/s per CPU core.
3. **p95 is above the 100 ms target even at low load** on this shared VM (p50 is
   67 ms). Phase 3 measured p95 about 100 ms with one client; here Locust, Vite
   and Postgres share the same 4 CPUs. The plan in `api_latency.md` still applies:
   a vectorised single-customer feature path and CatBoost's approximate SHAP
   (about 4x faster) are the two biggest wins, each to be measured before use.
4. **The login limit shows up in load tests.** Every simulated analyst comes from
   the same IP, so with more than 10 analysts some logins got 429 and waited
   `Retry-After` seconds. That is correct behaviour (10 logins a minute per IP),
   and a reminder that behind a proxy the API must read the real client IP
   (`uvicorn --proxy-headers`), or every user would share one limit.
5. **Monitoring saw it all.** During the runs the Health page and Prometheus
   showed the same p95 and request rates as Locust, and the 429s.

## Reproduce

See [`loadtest/README.md`](../../loadtest/README.md). The raw Locust CSV summaries
of these runs are in [`loadtest_runs/`](loadtest_runs/).
