"""Load the Phase 1 dataset (data/processed/*.csv) into Postgres.

    cd backend
    uv run alembic upgrade head
    uv run python -m app.db.seed                 # default folder: ../data/processed

It empties the tables first, so running it twice gives the same result.
Only the standard library csv module is used: the API image does not need pandas.
"""

from __future__ import annotations

import argparse
import csv
from collections.abc import Callable, Iterator
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, Table, insert, text

from app.db.session import engine as default_engine
from app.models import (
    Customer,
    Order,
    OrderItem,
    Product,
    Return,
    Seller,
    SimCustomerPersona,
    SimReturnLabel,
)

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "processed"
BATCH_SIZE = 5_000

Row = dict[str, str]
Record = dict[str, Any]


def code_to_int(code: str) -> int:
    """'C000123' -> 123, 'R0000045' -> 45."""
    return int(code[1:])


def opt_str(v: str) -> str | None:
    return v or None


def opt_int(v: str) -> int | None:
    return int(float(v)) if v else None


def opt_dt(v: str) -> datetime | None:
    return datetime.fromisoformat(v) if v else None


def to_bool(v: str) -> bool:
    return v.strip().lower() in {"true", "1"}


def read_csv(path: Path) -> Iterator[Row]:
    with path.open(newline="", encoding="utf-8") as f:
        yield from csv.DictReader(f)


def customer(r: Row) -> Record:
    return {
        "id": code_to_int(r["customer_id"]),
        "name": r["name"],
        "email": r["email"],
        "signup_date": date.fromisoformat(r["signup_date"][:10]),
        "city": r["city"][:80],
        "state": r["state"],
        "payment_pref": r["payment_pref"] or "credit_card",
    }


def persona(r: Row) -> Record:
    return {"customer_id": code_to_int(r["customer_id"]), "persona": r["persona"]}


def product(r: Row) -> Record:
    return {
        "id": r["product_id"],
        "category": r["category"],
        "category_group": r["category_group"],
        "weight_g": opt_int(r["product_weight_g"]),
        "photos_qty": opt_int(r["product_photos_qty"]),
    }


def seller(r: Row) -> Record:
    return {"id": r["seller_id"], "city": r["seller_city"][:80], "state": r["seller_state"]}


def order(r: Row) -> Record:
    return {
        "id": r["order_id"],
        "customer_id": code_to_int(r["customer_id"]),
        "purchased_at": opt_dt(r["purchased_at"]),
        "delivered_at": opt_dt(r["delivered_at"]),
        "estimated_delivery_at": opt_dt(r["estimated_delivery_at"]),
        "status": r["status"],
        "is_late": to_bool(r["is_late"]),
        "payment_type": opt_str(r["payment_type"]),
        "payment_installments": opt_int(r["payment_installments"]),
        "review_score": opt_int(r["review_score"]),
    }


class ItemIds:
    """Gives each order item an integer id and remembers it for the returns table."""

    def __init__(self) -> None:
        self.by_key: dict[tuple[str, int], int] = {}

    def __call__(self, r: Row) -> Record:
        item_id = len(self.by_key) + 1
        seq = int(r["order_item_id"])
        self.by_key[(r["order_id"], seq)] = item_id
        return {
            "id": item_id,
            "order_id": r["order_id"],
            "seq": seq,
            "product_id": r["product_id"],
            "seller_id": r["seller_id"],
            "price": Decimal(r["price"]),
            "freight_value": Decimal(r["freight_value"]),
        }


def return_row(item_ids: ItemIds) -> Callable[[Row], Record]:
    def build(r: Row) -> Record:
        return {
            "id": code_to_int(r["return_id"]),
            "order_item_id": item_ids.by_key[(r["order_id"], int(r["order_item_id"]))],
            "customer_id": code_to_int(r["customer_id"]),
            "requested_at": opt_dt(r["requested_at"]),
            "days_to_return": int(r["days_to_return"]),
            "reason": r["reason"],
            "reason_text": r["reason_text"],
            "refund_amount": Decimal(r["refund_amount"]),
            "inspection_result": r["inspection_result"],
            "inspected_at": opt_dt(r["inspected_at"]),
        }

    return build


def label(r: Row) -> Record:
    return {
        "return_id": code_to_int(r["return_id"]),
        "is_fraud": to_bool(r["is_fraud"]),
        "fraud_pattern": r["fraud_pattern"],
    }


def seed(data_dir: Path = DEFAULT_DATA_DIR, engine: Engine = default_engine) -> dict[str, int]:
    """Replace the contents of every Phase 1 table with the CSVs in data_dir."""
    item_ids = ItemIds()
    # Parents before children, so foreign keys are always satisfied.
    plan: list[tuple[Table, str, Callable[[Row], Record]]] = [
        (Customer.__table__, "customers.csv", customer),  # type: ignore[list-item]
        (SimCustomerPersona.__table__, "customers.csv", persona),  # type: ignore[list-item]
        (Product.__table__, "products.csv", product),  # type: ignore[list-item]
        (Seller.__table__, "sellers.csv", seller),  # type: ignore[list-item]
        (Order.__table__, "orders.csv", order),  # type: ignore[list-item]
        (OrderItem.__table__, "order_items.csv", item_ids),  # type: ignore[list-item]
        (Return.__table__, "returns.csv", return_row(item_ids)),  # type: ignore[list-item]
        (SimReturnLabel.__table__, "returns.csv", label),  # type: ignore[list-item]
    ]
    counts: dict[str, int] = {}
    with engine.begin() as conn:  # one transaction: all tables load, or none do
        names = ", ".join(table.name for table, _, _ in reversed(plan))
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
        for table, file_name, build in plan:
            batch: list[Record] = []
            total = 0
            for row in read_csv(data_dir / file_name):
                batch.append(build(row))
                if len(batch) >= BATCH_SIZE:
                    conn.execute(insert(table), batch)
                    total += len(batch)
                    batch = []
            if batch:
                conn.execute(insert(table), batch)
                total += len(batch)
            counts[table.name] = total
        # We inserted our own ids, so Postgres's id counters (sequences) never moved.
        # Move them past the largest id, or the next row the API inserts would reuse id 1.
        for name in ("customers", "order_items", "returns"):
            conn.execute(
                text(
                    f"SELECT setval(pg_get_serial_sequence('{name}', 'id'), "  # noqa: S608
                    f"(SELECT coalesce(max(id), 0) + 1 FROM {name}), false)"
                )
            )
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Load data/processed CSVs into Postgres.")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA_DIR)
    args = parser.parse_args()
    for name, n in seed(args.data).items():
        print(f"{name:<22} {n:>8,} rows")
    # The dashboard's customer list reads this summary table (Phase 3).
    from app.services.customer_features import refresh_customer_features

    with default_engine.begin() as conn:
        print(f"{'customer_features':<22} {refresh_customer_features(conn):>8,} rows")


if __name__ == "__main__":
    main()
