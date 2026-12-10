"""Load test for the ReturnGuard API with Locust.

Two kinds of simulated users hit the API at the same time, like in real life:

- CheckoutService (most of the traffic): the shop's checkout calls
  POST /score/return each time a customer asks to return an item. It sends the
  X-API-Key header. Requests are DRY RUNS by default (nothing is saved), so the
  test can run again and again on the same data.
- Analyst: a person on the dashboard. Logs in once, then opens the review queue,
  customer pages, analytics and the System health page, with pauses to "read".

A third class, PasswordGuesser, is OFF unless you name it on the command line.
It tries wrong passwords as fast as it can, to show the login rate limit (429s).

Where the order items come from: at the start, the test reads a few thousand
delivered, not-yet-returned order items from Postgres (LOADTEST_DB_URL), and every
scoring request picks one at random. Real ids, so the API does the full work:
database checks, history from Redis or Postgres, features, model, SHAP reasons.

Run it (see loadtest/README.md for the Docker command):
    locust -f locustfile.py --host http://localhost:8000
then open http://localhost:8089, or run headless:
    locust -f locustfile.py --host http://localhost:8000 --headless -u 50 -r 2 -t 3m \
        --csv results/run --html results/run.html CheckoutService Analyst
"""

from __future__ import annotations

import os
import random
import time
from datetime import timedelta
from typing import Any

import psycopg
from locust import HttpUser, between, events, tag, task
from locust.env import Environment

API_KEY = os.getenv("LOADTEST_API_KEY", "local-checkout-key")
DB_URL = os.getenv(
    "LOADTEST_DB_URL", "postgresql://returnguard:returnguard@localhost:5432/returnguard"
)
SAVE = os.getenv("LOADTEST_SAVE", "0") == "1"  # 1 = really save the returns (not repeatable)
ANALYST = (
    os.getenv("LOADTEST_ANALYST_EMAIL", "analyst@returnguard.dev"),
    os.getenv("LOADTEST_ANALYST_PASSWORD", "analyst-demo-pass"),
)

REASONS = ["size_issue", "defective", "not_as_described", "changed_mind", "wrong_item"]
TEXTS = [
    "dont want",
    "",
    "the sole came off after one day",
    "bad",
    "wrong colour sent",
    "too small",
]

ITEMS: list[dict[str, Any]] = []
CUSTOMERS: list[int] = []

ITEMS_SQL = """
SELECT o.customer_id, o.id, oi.seq, o.delivered_at
FROM orders o
JOIN order_items oi ON oi.order_id = o.id
LEFT JOIN returns r ON r.order_item_id = oi.id
WHERE r.id IS NULL AND o.delivered_at IS NOT NULL
ORDER BY random() LIMIT 5000
"""


@events.test_start.add_listener
def load_items(environment: Environment, **_: Any) -> None:
    """Runs once before any user starts."""
    with psycopg.connect(DB_URL) as conn:
        rows = conn.execute(ITEMS_SQL).fetchall()
        CUSTOMERS.extend(r[0] for r in conn.execute("SELECT id FROM customers").fetchall())
    ITEMS.extend(
        {"customer_id": c, "order_id": o, "item_seq": s, "delivered_at": d} for c, o, s, d in rows
    )
    if not ITEMS:
        raise RuntimeError("No order items found. Run the setup job first (see README).")
    print(f"load test: {len(ITEMS)} order items, {len(CUSTOMERS)} customers, save={SAVE}")


def score_body(rng: random.Random) -> dict[str, Any]:
    item = rng.choice(ITEMS)
    requested = item["delivered_at"] + timedelta(days=rng.randint(1, 14), hours=rng.randint(0, 23))
    return {
        "customer_id": item["customer_id"],
        "order_id": item["order_id"],
        "item_seq": item["item_seq"],
        "reason": rng.choice(REASONS),
        "reason_text": rng.choice(TEXTS),
        "requested_at": requested.isoformat() + "Z",
    }


class CheckoutService(HttpUser):
    """The shop's checkout: a return request every 1 to 3 seconds per simulated user."""

    weight = 8
    wait_time = between(1, 3)

    def on_start(self) -> None:
        self.rng = random.Random()  # noqa: S311 (test data)
        self.client.headers["X-API-Key"] = API_KEY

    @tag("score")
    @task
    def score_return(self) -> None:
        params = {} if SAVE else {"dry_run": "true"}
        with self.client.post(
            "/api/v1/score/return",
            params=params,
            json=score_body(self.rng),
            name="POST /score/return",
            catch_response=True,
        ) as r:
            # 409 = already returned (only with SAVE=1, when two users pick the same item).
            if r.status_code == 409:
                r.success()


class Analyst(HttpUser):
    """A person working the dashboard: reads a page, thinks, clicks the next one."""

    weight = 2
    wait_time = between(2, 6)

    def on_start(self) -> None:
        self.rng = random.Random()  # noqa: S311 (test data)
        # The login limit (10 a minute) is per IP address, and every simulated analyst
        # shares this machine's IP. So with more than 10 analysts some logins get 429:
        # that is the limiter working, so wait Retry-After seconds and try again.
        while True:
            with self.client.post(
                "/api/v1/auth/login",
                data={"username": ANALYST[0], "password": ANALYST[1]},
                name="POST /auth/login",
                catch_response=True,
            ) as r:
                if r.status_code == 429:
                    r.success()
                    wait = int(r.headers.get("Retry-After", "5"))
                elif r.status_code == 200:
                    token = r.json()["access_token"]
                    break
                else:
                    r.failure(f"login failed: {r.status_code}")
                    wait = 5
            time.sleep(wait)
        self.client.headers["Authorization"] = f"Bearer {token}"

    @task(4)
    def review_queue(self) -> None:
        self.client.get(
            "/api/v1/review-queue", params={"status": "open", "size": 25}, name="GET /review-queue"
        )

    @task(3)
    def customer(self) -> None:
        cid = self.rng.choice(CUSTOMERS)
        with self.client.get(
            f"/api/v1/customers/{cid}", name="GET /customers/{id}", catch_response=True
        ) as r:
            if r.status_code == 404:
                r.success()

    @task(2)
    def customers(self) -> None:
        self.client.get("/api/v1/customers", params={"size": 25}, name="GET /customers")

    @task(1)
    def analytics(self) -> None:
        self.client.get("/api/v1/analytics/summary", name="GET /analytics/summary")

    @task(1)
    def health_page(self) -> None:
        self.client.get("/api/v1/monitoring/api", name="GET /monitoring/api")
        self.client.get("/api/v1/monitoring/drift", name="GET /monitoring/drift")


class PasswordGuesser(HttpUser):
    """Off by default. Tries wrong passwords non-stop: after 10 a minute the API
    answers 429 Too Many Requests. Those 429s count as SUCCESS here, because the
    limiter doing its job is the expected result."""

    weight = 0
    fixed_count = 1
    wait_time = between(0.1, 0.3)

    @task
    def guess(self) -> None:
        with self.client.post(
            "/api/v1/auth/login",
            data={"username": ANALYST[0], "password": f"guess-{random.random()}"},  # noqa: S311
            name="POST /auth/login (wrong password)",
            catch_response=True,
        ) as r:
            if r.status_code in (401, 429):
                r.success()
            else:
                r.failure(f"expected 401 or 429, got {r.status_code}")
