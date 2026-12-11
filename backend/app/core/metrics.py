"""API monitoring: numbers about every request, in two forms.

1. **Prometheus metrics** at `GET /metrics`. Prometheus is the standard tool that
   visits ("scrapes") this URL every few seconds, stores the numbers over time and
   lets Grafana draw them. The three kinds we use:
   - Counter:   only goes up (requests served, scores given, requests refused).
   - Histogram: counts values into buckets (how many requests took under 50 ms,
     under 100 ms, ...). Prometheus turns the buckets into p50/p95/p99.
   - Gauge:     goes up and down (requests running right now, drift of a feature).

2. **A short in-memory window** of the last requests, which the dashboard's
   "System health" page turns into plain sentences ("2 of 1,000 requests failed
   in the last 15 minutes"). It lives in this process only, so it starts empty
   whenever the API restarts. Prometheus keeps the long history.

Label values are kept few on purpose. Using the route *template*
(`/api/v1/customers/{customer_id}`) instead of the real path keeps one time series
per endpoint, not one per customer, which would overload Prometheus.

Note: with several worker processes (`uvicorn --workers 4`) each process counts on
its own; Prometheus's multiprocess mode would merge them. We run one worker per
container, so each container is scraped separately.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import MutableMapping
from dataclasses import dataclass
from typing import Any

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, Info, ProcessCollector

# Our own registry (not the library's global one), so tests can build many apps
# without "duplicated timeseries" errors, and /metrics shows only our numbers plus
# the process ones we add below.
REGISTRY = CollectorRegistry(auto_describe=True)
# CPU seconds, memory and open files of this process (Linux only; empty elsewhere).
ProcessCollector(registry=REGISTRY)

# Seconds. Chosen around our target (p95 under 100 ms for scoring).
LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.15, 0.25, 0.5, 1.0, 2.5, 5.0)

HTTP_REQUESTS = Counter(
    "returnguard_http_requests",
    "HTTP requests served, by endpoint and status code",
    ["method", "route", "status"],
    registry=REGISTRY,
)
HTTP_LATENCY = Histogram(
    "returnguard_http_request_duration_seconds",
    "Time to answer a request, by endpoint",
    ["method", "route"],
    buckets=LATENCY_BUCKETS,
    registry=REGISTRY,
)
HTTP_IN_PROGRESS = Gauge(
    "returnguard_http_requests_in_progress",
    "Requests being handled right now",
    registry=REGISTRY,
)
RATE_LIMITED = Counter(
    "returnguard_rate_limited",
    "Requests refused with 429 because the caller sent too many",
    ["route"],
    registry=REGISTRY,
)
SCORES = Counter(
    "returnguard_scores",
    "Real-time scores given by POST /score/return",
    ["band", "scorer", "mode"],  # mode: saved, dry_run or replayed
    registry=REGISTRY,
)
SCORE_VALUE = Histogram(
    "returnguard_score_value",
    "Risk scores (0 to 100) given in real time. A shift here is the first sign of drift",
    buckets=(10, 20, 30, 40, 50, 60, 70, 80, 90, 100),
    registry=REGISTRY,
)
MODEL_INFO = Info("returnguard_model", "The model that is scoring right now", registry=REGISTRY)
DRIFT_PSI = Gauge(
    "returnguard_drift_psi",
    "Population Stability Index of the score or a feature, last time drift was checked",
    ["name"],
    registry=REGISTRY,
)


def route_label(scope: MutableMapping[str, Any]) -> str:
    """The route template FastAPI matched, or "unmatched" for unknown URLs (404s).
    Unknown URLs share one label so a scanner trying 10,000 paths cannot create
    10,000 time series."""
    # FastAPI 0.165+ keeps the full template (with the /api/v1 prefix) on the
    # "effective route"; scope["route"] only has the path inside its own router.
    fastapi_scope = scope.get("fastapi")
    effective = (
        fastapi_scope.get("effective_route_context") if isinstance(fastapi_scope, dict) else None
    )
    path = getattr(effective, "path", None) or getattr(scope.get("route"), "path", None)
    return path if isinstance(path, str) else "unmatched"


@dataclass(frozen=True, slots=True)
class RequestRecord:
    at: float  # time.time() when the request finished
    route: str
    method: str
    status: int
    duration_ms: float


class RecentRequests:
    """The last `max_items` requests, newest last. Thread-safe: sync endpoints run in
    a thread pool, so two requests can finish at the same moment."""

    def __init__(self, max_items: int = 50_000) -> None:
        self._items: deque[RequestRecord] = deque(maxlen=max_items)
        self._lock = threading.Lock()
        self.started_at = time.time()

    def add(self, record: RequestRecord) -> None:
        with self._lock:
            self._items.append(record)

    def since(self, cutoff: float) -> list[RequestRecord]:
        with self._lock:
            items = list(self._items)
        # Newest are at the end, so walk back until the cutoff.
        start = len(items)
        while start > 0 and items[start - 1].at >= cutoff:
            start -= 1
        return items[start:]

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
        self.started_at = time.time()


RECENT = RecentRequests()

# Paths not worth counting: the metrics scrape itself and the liveness probe would
# otherwise be most of the traffic on a quiet system.
UNTRACKED_PATHS = frozenset({"/metrics", "/api/v1/health", "/api/v1/health/ready"})


def observe_request(route: str, method: str, status: int, seconds: float) -> None:
    HTTP_REQUESTS.labels(method, route, str(status)).inc()
    HTTP_LATENCY.labels(method, route).observe(seconds)
    if status == 429:
        RATE_LIMITED.labels(route).inc()
    RECENT.add(RequestRecord(time.time(), route, method, status, round(seconds * 1000, 2)))


def observe_score(band: str, scorer: str, score: int, mode: str) -> None:
    SCORES.labels(band, scorer, mode).inc()
    if mode != "replayed":
        SCORE_VALUE.observe(score)


def set_model_info(version: str, scorer: str) -> None:
    MODEL_INFO.info({"version": version, "scorer": scorer})
