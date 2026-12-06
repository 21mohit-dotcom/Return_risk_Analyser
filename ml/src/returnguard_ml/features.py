"""Leak-free customer-history features for each return request.

The golden rule: when scoring a return requested at time T, use only facts that
were known *before* T. That means:
  - orders purchased before T,
  - earlier returns requested before T,
  - warehouse inspection results that came back before T (never this return's own).
Breaking this rule is called data leakage: the model looks great offline and fails live.
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

HIGH_RISK_GROUPS = frozenset({"fashion", "electronics"})
SUSPICIOUS_INSPECTIONS = frozenset({"used", "mismatch", "not_received"})
VAGUE_MAX_WORDS = 3
_VAGUE_PATTERN = re.compile(r"^(|not good|dont want|not ok|bad|return it|no reason)$")


def is_vague(text: object) -> bool:
    """A reason text with no real information ("bad", "dont want", empty)."""
    t = "" if not isinstance(text, str) else text.strip().lower()
    return bool(_VAGUE_PATTERN.match(t)) or len(t.split()) == 0


FEATURE_COLUMNS = [
    "orders_before",
    "returns_before",
    "return_ratio",
    "returns_last_30d",
    "vague_reasons_before",
    "avg_days_to_return_before",
    "fast_returns_before",
    "low_rating_returns_before",
    "suspicious_inspections_before",
    "account_age_days",
    "days_to_return",
    "refund_amount",
    "is_vague_reason",
    "is_high_risk_category",
]


def build_return_features(
    returns: pd.DataFrame, orders: pd.DataFrame, customers: pd.DataFrame
) -> pd.DataFrame:
    """One row per return with history features computed as of its request time."""
    r = returns.copy()
    r["requested_at"] = pd.to_datetime(r["requested_at"])
    r["inspected_at"] = pd.to_datetime(r["inspected_at"])
    r = r.merge(orders[["order_id", "review_score"]], on="order_id", how="left")
    r["is_vague_reason"] = r["reason_text"].map(is_vague).astype(int)
    r["is_fast"] = (r["days_to_return"] <= 2).astype(int)
    r["is_low_rating"] = (r["review_score"] <= 2).astype(int)
    r["is_suspicious_inspection"] = r["inspection_result"].isin(SUSPICIOUS_INSPECTIONS).astype(int)
    r["is_high_risk_category"] = r["category_group"].isin(HIGH_RISK_GROUPS).astype(int)
    r = r.sort_values(["customer_id", "requested_at"]).reset_index(drop=True)

    purchased = pd.to_datetime(orders["purchased_at"])
    order_times = (
        pd.DataFrame({"customer_id": orders["customer_id"], "t": purchased})
        .sort_values("t")
        .groupby("customer_id")["t"]
        .apply(lambda s: s.to_numpy())
    )

    out: dict[str, list[float]] = {c: [] for c in FEATURE_COLUMNS[:9]}
    for cid, grp in r.groupby("customer_id", sort=False):
        times = order_times.get(cid, np.array([], dtype="datetime64[ns]"))
        req = grp["requested_at"].to_numpy()
        insp = grp["inspected_at"].to_numpy()
        days = grp["days_to_return"].to_numpy(dtype=float)
        vague = grp["is_vague_reason"].to_numpy()
        fast = grp["is_fast"].to_numpy()
        low = grp["is_low_rating"].to_numpy()
        susp = grp["is_suspicious_inspection"].to_numpy()
        for i in range(len(grp)):
            now = req[i]
            prev = req < now  # strictly earlier returns
            n_orders = int(np.searchsorted(times, now, side="left"))
            n_prev = int(prev.sum())
            out["orders_before"].append(n_orders)
            out["returns_before"].append(n_prev)
            out["return_ratio"].append(n_prev / n_orders if n_orders else 0.0)
            out["returns_last_30d"].append(
                int((prev & (req >= now - np.timedelta64(30, "D"))).sum())
            )
            out["vague_reasons_before"].append(int(vague[prev].sum()))
            out["avg_days_to_return_before"].append(float(days[prev].mean()) if n_prev else -1.0)
            out["fast_returns_before"].append(int(fast[prev].sum()))
            out["low_rating_returns_before"].append(int(low[prev].sum()))
            # Only inspections that had finished before this request.
            out["suspicious_inspections_before"].append(int(susp[insp < now].sum()))
    for col, values in out.items():
        r[col] = values

    signup = pd.to_datetime(r["customer_id"].map(customers.set_index("customer_id")["signup_date"]))
    r["account_age_days"] = (r["requested_at"] - signup).dt.days.clip(lower=0)
    return r.sort_values("requested_at").reset_index(drop=True)
