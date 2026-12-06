"""Measure POST /score/return latency against a running API.

    uv run python -m scripts.bench_score                    # 300 requests, 1 at a time
    uv run python -m scripts.bench_score -n 500 -c 8        # 8 in parallel
    uv run python -m scripts.bench_score --save             # also save the returns

It picks random delivered, not-yet-returned order items from the database and asks
for a return 1 to 14 days after delivery. By default it sends dry runs (nothing is
saved), so you can run it again and again. The first request per customer misses
the Redis cache; repeats hit it, like a real customer browsing their orders.
Only the standard library is used for HTTP, so the numbers are the API's, not a client's.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

from sqlalchemy import text

from app.db.session import engine

SQL = """
SELECT o.customer_id, o.id, oi.seq, o.delivered_at
FROM orders o
JOIN order_items oi ON oi.order_id = o.id
LEFT JOIN returns r ON r.order_item_id = oi.id
WHERE r.id IS NULL AND o.delivered_at IS NOT NULL
ORDER BY random() LIMIT :n
"""
REASONS = ["size_issue", "defective", "not_as_described", "changed_mind", "wrong_item"]
TEXTS = ["dont want", "", "the sole came off after one day", "bad", "wrong colour sent"]


def payloads(n: int, seed: int) -> list[dict[str, Any]]:
    rng = random.Random(seed)  # noqa: S311 (test data, not security)
    with engine.connect() as conn:
        conn.execute(text("SELECT setseed(:s)"), {"s": (seed % 1000) / 1000})
        rows = conn.execute(text(SQL), {"n": n}).all()
    return [
        {
            "customer_id": cid,
            "order_id": oid,
            "item_seq": seq,
            "reason": rng.choice(REASONS),
            "reason_text": rng.choice(TEXTS),
            "requested_at": (delivered + timedelta(days=rng.randint(1, 14))).isoformat(),
        }
        for cid, oid, seq, delivered in rows
    ]


def call(url: str, key: str, body: dict[str, Any]) -> tuple[float, int, str]:
    req = urllib.request.Request(  # noqa: S310 (local URL given by the user)
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "X-API-Key": key},
        method="POST",
    )
    started = time.perf_counter()
    with urllib.request.urlopen(req) as resp:  # noqa: S310
        payload = json.loads(resp.read())
        status = resp.status
    return (time.perf_counter() - started) * 1000, status, payload["scorer"]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--key", default="local-checkout-key")
    parser.add_argument("-n", type=int, default=300)
    parser.add_argument("-c", "--concurrency", type=int, default=1)
    parser.add_argument("--save", action="store_true", help="save returns (not a dry run)")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    bodies = payloads(args.n, args.seed)
    if len(bodies) < 2:
        raise SystemExit("Not enough unreturned order items: run `make demo` first.")
    url = f"{args.url}/api/v1/score/return" + ("" if args.save else "?dry_run=true")
    call(f"{args.url}/api/v1/score/return?dry_run=true", args.key, bodies[0])  # warm-up
    started = time.perf_counter()
    with ThreadPoolExecutor(args.concurrency) as pool:
        results = list(pool.map(lambda b: call(url, args.key, b), bodies))
    wall = time.perf_counter() - started

    ms = sorted(r[0] for r in results)
    q = statistics.quantiles(ms, n=100)
    print(f"{len(ms)} requests, concurrency {args.concurrency}, {len(ms) / wall:.1f} req/s")
    print(f"p50 {q[49]:.1f} ms   p95 {q[94]:.1f} ms   p99 {q[98]:.1f} ms   max {ms[-1]:.1f} ms")
    print(f"scored by: {sorted({r[2] for r in results})}")


if __name__ == "__main__":
    main()
