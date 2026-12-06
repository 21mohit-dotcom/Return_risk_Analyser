"""Refresh the per-customer summary table (customer_features) with one SQL statement.

The dashboard's customer list filters and sorts by return ratio and latest score.
Computing those with joins over every order and return on each page view would be
slow, so we pre-compute one row per customer:
  - for everyone, by the batch job (app/jobs/score_returns.py), and
  - for one customer, right after the API scores a new return for them.

`INSERT ... ON CONFLICT DO UPDATE` is an "upsert": insert the row, or update it if
the customer already has one.
"""

from sqlalchemy import Connection, bindparam, text

# Mirrors returnguard_ml.features.is_vague (tests/test_customer_features.py checks it).
VAGUE_TEXTS = ("", "not good", "dont want", "not ok", "bad", "return it", "no reason")
FAILED_INSPECTIONS = ("used", "mismatch", "not_received")

_UPSERT = """
WITH o AS (
    SELECT customer_id, count(*) AS n FROM orders {where} GROUP BY customer_id
), r AS (
    SELECT customer_id,
           count(*) AS n,
           sum(refund_amount) AS refund,
           sum(CASE WHEN lower(trim(reason_text)) IN :vague THEN 1 ELSE 0 END) AS vague,
           sum(CASE WHEN inspection_result IN :failed THEN 1 ELSE 0 END) AS failed,
           max(requested_at) AS last_at
    FROM returns {where} GROUP BY customer_id
), top_cat AS (
    SELECT DISTINCT ON (ret.customer_id) ret.customer_id, p.category_group
    FROM returns ret
    JOIN order_items oi ON oi.id = ret.order_item_id
    JOIN products p ON p.id = oi.product_id
    {where_ret}
    GROUP BY ret.customer_id, p.category_group
    ORDER BY ret.customer_id, count(*) DESC, p.category_group
), latest AS (
    SELECT DISTINCT ON (customer_id) customer_id, score, band
    FROM risk_scores {where}
    ORDER BY customer_id, scored_at DESC, id DESC
), best AS (
    SELECT customer_id, max(score) AS max_score FROM risk_scores {where} GROUP BY customer_id
), fraud AS (
    SELECT ret.customer_id, count(*) AS n
    FROM review_cases rc JOIN returns ret ON ret.id = rc.return_id
    WHERE rc.decision = 'fraud' {and_ret}
    GROUP BY ret.customer_id
)
INSERT INTO customer_features (
    customer_id, orders_count, returns_count, return_ratio, refund_total,
    vague_reason_returns, failed_inspections, top_return_category, last_return_at,
    latest_score, latest_band, max_score, confirmed_fraud_cases, updated_at
)
SELECT c.id,
       coalesce(o.n, 0),
       coalesce(r.n, 0),
       CASE WHEN coalesce(o.n, 0) > 0 THEN coalesce(r.n, 0)::float / o.n ELSE 0 END,
       coalesce(r.refund, 0),
       coalesce(r.vague, 0),
       coalesce(r.failed, 0),
       top_cat.category_group,
       r.last_at,
       latest.score,
       latest.band,
       best.max_score,
       coalesce(fraud.n, 0),
       now()
FROM customers c
LEFT JOIN o ON o.customer_id = c.id
LEFT JOIN r ON r.customer_id = c.id
LEFT JOIN top_cat ON top_cat.customer_id = c.id
LEFT JOIN latest ON latest.customer_id = c.id
LEFT JOIN best ON best.customer_id = c.id
LEFT JOIN fraud ON fraud.customer_id = c.id
{where_c}
ON CONFLICT (customer_id) DO UPDATE SET
    orders_count = EXCLUDED.orders_count,
    returns_count = EXCLUDED.returns_count,
    return_ratio = EXCLUDED.return_ratio,
    refund_total = EXCLUDED.refund_total,
    vague_reason_returns = EXCLUDED.vague_reason_returns,
    failed_inspections = EXCLUDED.failed_inspections,
    top_return_category = EXCLUDED.top_return_category,
    last_return_at = EXCLUDED.last_return_at,
    latest_score = EXCLUDED.latest_score,
    latest_band = EXCLUDED.latest_band,
    max_score = EXCLUDED.max_score,
    confirmed_fraud_cases = EXCLUDED.confirmed_fraud_cases,
    updated_at = EXCLUDED.updated_at
"""


def refresh_customer_features(conn: Connection, customer_id: int | None = None) -> int:
    """Recompute the summary for one customer, or for everyone with None. Returns rows."""
    one = customer_id is not None
    sql = _UPSERT.format(
        where="WHERE customer_id = :cid" if one else "",
        where_ret="WHERE ret.customer_id = :cid" if one else "",
        and_ret="AND ret.customer_id = :cid" if one else "",
        where_c="WHERE c.id = :cid" if one else "",
    )
    params: dict[str, object] = {"vague": VAGUE_TEXTS, "failed": FAILED_INSPECTIONS}
    if one:
        params["cid"] = customer_id
    # "expanding" turns a Python tuple into IN ('a', 'b', ...) safely.
    stmt = text(sql).bindparams(
        bindparam("vague", expanding=True), bindparam("failed", expanding=True)
    )
    return conn.execute(stmt, params).rowcount
