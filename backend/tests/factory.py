"""A small, seeded, fake dataset in the exact CSV format of data/processed/.

Big enough to give customers real histories (several orders and returns, failed
inspections, both fraud and honest labels), small enough to load in a second.
Used by the integration tests (loaded into Postgres with app.db.seed) and to train
a tiny real model for the API tests.
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

GROUPS = ["fashion", "electronics", "beauty", "home", "other"]
REASONS = ["size_issue", "defective", "not_as_described", "changed_mind", "wrong_item"]
TEXTS = ["dont want", "bad", "", "the zip broke on day two", "arrived scratched", "wrong size"]
START = datetime(2017, 1, 10)


def _write(path: Path, header: list[str], rows: Sequence[Sequence[object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def write_dataset(dest: Path, n_customers: int = 60, seed: int = 0) -> Path:
    rng = np.random.default_rng(seed)
    dest.mkdir(parents=True, exist_ok=True)
    products = [
        [f"p{i}", f"cat_{GROUPS[i % 5]}", GROUPS[i % 5], 300 + 50 * i, 1 + i % 4] for i in range(25)
    ]
    customers, orders, items, returns = [], [], [], []
    rid = 0
    for c in range(1, n_customers + 1):
        cid = f"C{c:06d}"
        abuser = c % 5 == 0
        signup = START + timedelta(days=int(rng.integers(0, 200)))
        customers.append(
            [
                cid,
                f"Customer {c}",
                f"c{c:06d}@example.com",
                "sao paulo",
                "SP",
                "wardrobing" if abuser else "honest",
                signup.date().isoformat(),
                "credit_card",
            ]
        )
        t = signup + timedelta(days=int(rng.integers(1, 60)))
        for k in range(int(rng.integers(3, 9))):
            oid = f"o{c}_{k}"
            delivered = rng.random() < 0.93
            delivered_at = t + timedelta(days=int(rng.integers(3, 10)), hours=5)
            orders.append(
                [
                    oid,
                    cid,
                    f"x{c}_{k}",
                    t.isoformat(sep=" "),
                    delivered_at.isoformat(sep=" ") if delivered else "",
                    (t + timedelta(days=12)).isoformat(sep=" "),
                    "delivered" if delivered else "canceled",
                    str(bool(delivered and rng.random() < 0.1)),
                    "credit_card",
                    "2.0",
                    str(float(rng.integers(1, 6))),
                ]
            )
            for seq in range(1, int(rng.integers(1, 3)) + 1):
                p = products[int(rng.integers(0, len(products)))]
                price = round(float(rng.uniform(20, 900)), 2)
                freight = round(float(rng.uniform(5, 40)), 2)
                items.append([oid, seq, p[0], "s1", f"{price:.2f}", f"{freight:.2f}"])
                if not delivered or rng.random() > (0.6 if abuser else 0.25):
                    continue
                rid += 1
                days = int(rng.integers(0, 3) if abuser else rng.integers(1, 15))
                requested = delivered_at + timedelta(days=days, hours=2)
                fraud = abuser and rng.random() < 0.8
                inspection = (
                    rng.choice(["used", "mismatch", "not_received"])
                    if fraud
                    else rng.choice(["ok", "ok", "damaged"])
                )
                returns.append(
                    [
                        f"R{rid:07d}",
                        oid,
                        seq,
                        cid,
                        p[0],
                        p[2],
                        requested.isoformat(sep=" "),
                        days,
                        REASONS[int(rng.integers(0, 5))],
                        TEXTS[int(rng.integers(0, len(TEXTS)))],
                        f"{price + freight:.2f}",
                        inspection,
                        (requested + timedelta(days=7)).isoformat(sep=" "),
                        "wardrobing" if fraud else "none",
                        int(fraud),
                    ]
                )
            t += timedelta(days=int(rng.integers(5, 60)))

    _write(
        dest / "customers.csv",
        ["customer_id", "name", "email", "city", "state", "persona", "signup_date", "payment_pref"],
        customers,
    )
    _write(
        dest / "products.csv",
        ["product_id", "category", "category_group", "product_weight_g", "product_photos_qty"],
        products,
    )
    _write(
        dest / "sellers.csv",
        ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"],
        [["s1", 1000, "sao paulo", "SP"]],
    )
    _write(
        dest / "orders.csv",
        [
            "order_id",
            "customer_id",
            "olist_customer_id",
            "purchased_at",
            "delivered_at",
            "estimated_delivery_at",
            "status",
            "is_late",
            "payment_type",
            "payment_installments",
            "review_score",
        ],
        orders,
    )
    _write(
        dest / "order_items.csv",
        ["order_id", "order_item_id", "product_id", "seller_id", "price", "freight_value"],
        items,
    )
    _write(
        dest / "returns.csv",
        [
            "return_id",
            "order_id",
            "order_item_id",
            "customer_id",
            "product_id",
            "category_group",
            "requested_at",
            "days_to_return",
            "reason",
            "reason_text",
            "refund_amount",
            "inspection_result",
            "inspected_at",
            "fraud_pattern",
            "is_fraud",
        ],
        returns,
    )
    return dest
