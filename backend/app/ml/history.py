"""A customer's raw history, in the exact shape the training code expects.

Training reads CSV files (data/processed/*.csv) into pandas tables and calls
`build_model_frame(tables)`. To make serving match training, the API builds the
same five tables, but only with one customer's rows, straight from Postgres.

The rows are plain JSON-friendly dicts so the whole history can be cached in Redis
(see app/ml/cache.py) and turned back into pandas tables later.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

Record = dict[str, Any]
History = dict[str, list[Record]]  # table name -> rows

# Column names match the CSVs written by ml/src/returnguard_ml/data/simulate.py.
# {where} becomes "WHERE <column> = :cid" for one customer (fast: uses the
# customer_id indexes), or nothing when a batch job reads every customer.
_QUERIES: dict[str, tuple[str, str]] = {
    "customers": (
        "c.id",
        """
        SELECT c.id AS customer_id, c.signup_date
        FROM customers c {where}
    """,
    ),
    "orders": (
        "o.customer_id",
        """
        SELECT o.id AS order_id, o.customer_id, o.purchased_at, o.delivered_at,
               o.estimated_delivery_at, o.status, o.is_late, o.payment_type,
               o.payment_installments, o.review_score
        FROM orders o {where}
    """,
    ),
    "order_items": (
        "o.customer_id",
        """
        SELECT oi.order_id, oi.seq AS order_item_id, oi.product_id, oi.seller_id,
               oi.price, oi.freight_value
        FROM order_items oi JOIN orders o ON o.id = oi.order_id {where}
    """,
    ),
    "products": (
        "o.customer_id",
        """
        SELECT DISTINCT p.id AS product_id, p.category, p.category_group,
               p.weight_g AS product_weight_g, p.photos_qty AS product_photos_qty
        FROM products p
        JOIN order_items oi ON oi.product_id = p.id
        JOIN orders o ON o.id = oi.order_id {where}
    """,
    ),
    # Labels are deliberately NOT read: is_fraud / fraud_pattern are placeholders,
    # because the training code expects the columns but a live system never knows them.
    "returns": (
        "r.customer_id",
        """
        SELECT r.id AS return_id, oi.order_id, oi.seq AS order_item_id, r.customer_id,
               oi.product_id, p.category_group, r.requested_at, r.days_to_return,
               r.reason, r.reason_text, r.refund_amount, r.inspection_result,
               r.inspected_at, 'unknown' AS fraud_pattern, 0 AS is_fraud
        FROM returns r
        JOIN order_items oi ON oi.id = r.order_item_id
        JOIN products p ON p.id = oi.product_id {where}
    """,
    ),
}


def _plain(value: Any) -> Any:
    """Database types -> JSON types (dates as ISO text, money as float)."""
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def load_history(conn: Connection, customer_id: int | None) -> History:
    """Every row the feature code needs for one customer (or all, with None)."""
    history: History = {}
    for table, (column, sql) in _QUERIES.items():
        where = "" if customer_id is None else f"WHERE {column} = :cid"
        params = {} if customer_id is None else {"cid": customer_id}
        rows = conn.execute(text(sql.format(where=where)), params).mappings()
        history[table] = [{k: _plain(v) for k, v in row.items()} for row in rows]
    return history
