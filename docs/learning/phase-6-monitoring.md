# Phase 6: monitoring, rate limiting and load testing

Three things every real API needs after it works:

1. **Monitoring**: know when it is broken or slow, and when the model's world changes.
2. **Rate limiting**: stop one caller from hurting everyone else.
3. **Load testing**: know how much traffic it can take, before real users find out.

This guide explains each one in simple words, then what to say in an interview.

---

## 1. Monitoring

### 1a. API metrics (`GET /metrics`)

Every request passes through one function in `backend/app/main.py`
(`request_context`). It already gave each request an id and wrote a log line.
Now it also counts the request in `backend/app/core/metrics.py`:

| Metric | Type | What it answers |
|---|---|---|
| `returnguard_http_requests_total{method, route, status}` | Counter | How many requests, which endpoints, how many failed? |
| `returnguard_http_request_duration_seconds{method, route}` | Histogram | How fast? (p50, p95, p99) |
| `returnguard_http_requests_in_progress` | Gauge | How busy right now? |
| `returnguard_rate_limited_total{route}` | Counter | How many were refused with 429? |
| `returnguard_scores_total{band, scorer, mode}` | Counter | How many scores, which band, model or backup rules? |
| `returnguard_score_value` | Histogram | Are the scores shifting? |
| `returnguard_drift_psi{name}` | Gauge | How much did each input drift? |
| `returnguard_model_info{version}` | Info | Which model is live? |

Three metric types, in one line each:
- **Counter**: only goes up (like a car's odometer).
- **Gauge**: goes up and down (like a speedometer).
- **Histogram**: counts values into buckets ("under 50 ms", "under 100 ms", ...),
  so Prometheus can work out p95 later.

Open http://localhost:8000/metrics to see the raw text. **Prometheus** is a tool
that visits this page every 5 seconds and stores the numbers over time.
**Grafana** draws them as charts. Both are in docker compose (optional):

```powershell
docker compose --profile monitoring up -d prometheus grafana
```

- Grafana: http://localhost:3000 (admin / admin): dashboard **ReturnGuard API**.
- Prometheus: http://localhost:9090/alerts shows 5 alert rules (error rate, slow
  scoring, many 429s, backup rules scoring, drift) from `docker/prometheus/alerts.yml`.

**One important detail: the route label.** We label by the route *template*
(`/api/v1/customers/{customer_id}`), never the real URL (`/api/v1/customers/123`).
With real URLs, every customer would create a new time series and Prometheus would
run out of memory. This problem is called **high cardinality**. Unknown URLs all
share one label, `unmatched`, so a bot trying 10,000 random paths cannot blow it up.

### 1b. The dashboard's Health page (`/health`)

Prometheus is for engineers. Analysts get the **Health** page in plain sentences:

- **Is the API working?** Requests, server errors, requests refused by the rate
  limit, typical and p95 response time, requests per minute for the last hour, the
  busiest endpoints, and real-time scoring in the last 24 hours (from the database).
  It reads `GET /api/v1/monitoring/api`, which uses a small in-memory list of the
  last 50,000 requests (`RecentRequests` in `metrics.py`). It refreshes every 15 s.
- **Is the model still seeing the same kind of returns?** That is drift, next.

### 1c. Drift (`GET /api/v1/monitoring/drift`)

A model learns patterns from past data. If new returns look different (a new
product mix, a festival sale, a fraud ring, or a bug that sends `price = 0`), the
model quietly gets worse. We only learn about it weeks later, when analysts have
labelled enough returns. **Drift monitoring is the early warning**: it watches the
*inputs* and the *scores*, which we have at once, without waiting for labels.

How we measure it (`backend/app/services/monitoring.py`):

1. **Two periods.** Reference = the first 60 days of scored returns (how the world
   looked when the model started). Current = the latest 30 days.
2. **Bins.** For each input, split the reference values into 10 equal groups
   (deciles). Count what share of current returns falls in each group.
3. **PSI (Population Stability Index)**: for each bin add
   `(current% - reference%) x ln(current% / reference%)`.
4. **Read it**: under 0.1 stable, 0.1 to 0.25 worth watching, above 0.25 drift.
   Banks have used these cut-offs for credit scores for decades.

We do this for the score and for every model input (35+ of them) and show the
inputs that moved most.

What it shows on the demo data: **drift**. The latest returns (Sep to Oct 2018)
were delivered much closer to the estimated date (`days_vs_estimate` median -14 days
before, -5 now; PSI 0.70) and are requested later after delivery. The reason is
real: Olist's last months have fewer early deliveries, and the data stops in
October 2018, so only some returns of the last weeks are in it yet. Exactly the
kind of thing drift monitoring is for: it says "look here", a person finds out why.

Two honest limits (good to say in an interview):
- **Small samples look like drift.** With n returns per period, PSI over 10 bins
  has a noise floor of about `9 x (1/n_ref + 1/n_cur)`. So we need at least 200
  returns in each period (noise about 0.05), and widen a quiet current period a week
  at a time until it has enough.
- **Drift is not proof the model is worse.** It is a reason to look. Proof comes
  from labels: the Retraining page compares models on reviewed returns.

---

## 2. Rate limiting

`backend/app/core/rate_limit.py`.

**Why.** Without limits: a script can try thousands of passwords a minute; a bug in
the checkout service that retries in a loop can fill every worker so everyone gets
slow answers; and every score costs CPU.

**The limits** (all changeable with environment variables):

| Endpoint | Limit | Counted per |
|---|---|---|
| `POST /auth/login` | 10 a minute | IP address |
| `POST /score/return`, checkout service (API key) | 3000 a minute | API key |
| `POST /score/return`, a person (dashboard) | 60 a minute | user |
| everything else | 300 a minute | caller and endpoint |
| `/health`, `/health/ready`, `/metrics` | no limit | |

**How it works.**
1. Find out **who** is calling: a valid API key, else a valid login token, else the
   IP address. Only a *valid* key or token counts, or an attacker could send a new
   fake token every time and get a fresh limit.
2. **Moving window in Redis**: Redis keeps the times of that caller's last requests.
   If there are already 10 in the last 60 seconds, the 11th is refused.
   Why a moving window and not "reset at the start of every minute" (fixed window)?
   With a fixed window someone can send 10 at 12:00:59 and 10 more at 12:01:00:
   20 in two seconds. A moving window never allows that.
3. **Why Redis and not memory?** In production there are several API containers.
   Redis is shared, so the limit is one limit for all of them.
4. **Answer**: refused requests get **429 Too Many Requests** with a `Retry-After`
   header (seconds to wait). Every allowed answer carries `X-RateLimit-Limit` and
   `X-RateLimit-Remaining`, so a good client can slow down before it is refused.
5. **If Redis is down**, the limiter counts in memory instead (and tries Redis
   again every 30 s). A broken limiter must never take the API down.

**Why not slowapi?** The plan was slowapi. We use `limits`, the library slowapi is
built on, from a FastAPI *dependency* instead. Reason found while building: with
FastAPI 0.165 (new nested routers) slowapi's middleware cannot find our routes,
so its default limits silently did nothing. A dependency also runs *before* the
database session and the endpoint, so a refused request costs almost nothing.

Try it: log in with a wrong password 11 times on http://localhost:8000/docs.
The 11th answer is a 429.

---

## 3. Load testing (Locust)

`loadtest/locustfile.py` and `loadtest/README.md` (commands).
Results and what they mean: [`docs/results/load_test.md`](../results/load_test.md).

Locust starts many simulated users. Each one runs a small Python script in a loop:
the checkout service scores returns, analysts click through the dashboard. We ramp
up users (10, 25, 50) and watch two numbers: **throughput** (requests per second)
and **p95 response time**.

The key idea is **saturation**. One API worker can only score about N returns a
second (scoring is CPU work in Python). Below N, response time stays flat. Above
N, requests wait in a queue and p95 shoots up, while throughput stops growing.
That point tells you how many workers (or containers) you need for a given traffic.

---

## Interview talking points

**"How do you monitor your ML API?"**
> Two layers. Service health: request rate, error rate and latency per endpoint
> (the RED method: Rate, Errors, Duration) exported as Prometheus metrics, with
> Grafana dashboards and alert rules for error rate, p95 latency, 429s and model
> fallback. Model health: drift of inputs and scores with PSI against a reference
> window, shown in plain language on the dashboard, because fraud labels arrive
> weeks late and drift is the early signal.

**"Why label metrics by route template?"**
> Cardinality. One time series per label combination; raw URLs with ids would create
> millions and crash Prometheus. Unknown paths share one "unmatched" label.

**"What is PSI and what are its weaknesses?"**
> Binned comparison of two distributions: sum of (cur - ref) x ln(cur / ref).
> Under 0.1 stable, over 0.25 significant. Weaknesses: depends on binning, biased
> upwards for small samples (I set a minimum of 200 per window for that reason), and
> it detects change, not harm. Labels decide whether to retrain.

**"How does your rate limiter work across many servers?"**
> Moving window per caller in Redis, so all instances share counts. Identity is a
> verified API key, a verified JWT subject or the IP. 429 with Retry-After. If Redis
> fails it degrades to per-process memory instead of failing requests (fail open,
> but still limited).

**"Fixed window vs sliding window vs token bucket?"**
> Fixed window allows 2x bursts at the boundary. Moving (sliding) window is exact but
> stores a timestamp per request. Token bucket allows controlled bursts with constant
> memory; good for APIs with bursty clients. For login, exactness matters more.

**"What did the load test show?"**
> Read the numbers from `docs/results/load_test.md`: where one worker saturated,
> what p95 did after that, and how 4 workers changed it. The point to make:
> scoring is CPU-bound Python, so throughput scales with processes, not threads,
> and the capacity number tells you how many containers you need.

**"What would you add next?"**
> Prometheus multiprocess mode or one worker per container; OpenTelemetry tracing to
> see time per step (DB, features, SHAP); Alertmanager to Slack; drift computed by a
> nightly job instead of on page load; label-based performance monitoring
> (precision/recall on reviewed cases per week).
