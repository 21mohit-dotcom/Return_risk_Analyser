"""Reason codes: why did the model flag this return?

Each model family computes exact TreeSHAP values (see `zoo.py`: LightGBM's
`pred_contrib`, XGBoost's `pred_contribs`, CatBoost's `ShapValues`, or the `shap`
library for Random Forest). Each value is how much one
feature pushed this return's score up or down, in log-odds, from the average.
The base value plus all contributions equals the model's raw score exactly.

We turn the largest positive pushes into short sentences an analyst can read.
"""

from __future__ import annotations

import re
from collections.abc import Callable

import numpy as np
import pandas as pd

ReasonText = Callable[[pd.Series], str]

# Human wording per feature. Every model feature should appear here
# (tests/test_model_explain.py checks it).
REASON_TEXT: dict[str, ReasonText] = {
    "orders_before": lambda r: f"{r['orders_before']:.0f} orders placed before this return",
    "returns_before": lambda r: f"{r['returns_before']:.0f} earlier returns",
    "return_ratio": lambda r: f"returned {r['return_ratio']:.0%} of past orders",
    "returns_last_30d": lambda r: f"{r['returns_last_30d']:.0f} returns in the last 30 days",
    "vague_reasons_before": lambda r: (
        f"{r['vague_reasons_before']:.0f} earlier returns gave a vague reason"
    ),
    "avg_days_to_return_before": lambda r: (
        f"past returns came back after {r['avg_days_to_return_before']:.1f} days on average"
    ),
    "fast_returns_before": lambda r: (
        f"{r['fast_returns_before']:.0f} earlier returns within 2 days of delivery"
    ),
    "low_rating_returns_before": lambda r: (
        f"{r['low_rating_returns_before']:.0f} earlier returns on orders rated 1 or 2 stars"
    ),
    "suspicious_inspections_before": lambda r: (
        f"{r['suspicious_inspections_before']:.0f} earlier returns failed inspection"
    ),
    "account_age_days": lambda r: f"account is {r['account_age_days']:.0f} days old",
    "days_to_return": lambda r: f"returned {r['days_to_return']:.0f} days after delivery",
    "refund_amount": lambda r: f"refund of R$ {r['refund_amount']:,.2f}",
    "is_vague_reason": lambda r: (
        "reason text is vague" if r["is_vague_reason"] else "reason text is specific"
    ),
    "is_high_risk_category": lambda r: (
        "fashion or electronics item" if r["is_high_risk_category"] else "lower-risk category"
    ),
    "returns_last_7d": lambda r: f"{r['returns_last_7d']:.0f} returns in the last 7 days",
    "orders_last_30d": lambda r: f"{r['orders_last_30d']:.0f} orders in the last 30 days",
    "refund_sum_before": lambda r: f"R$ {r['refund_sum_before']:,.0f} refunded before",
    "days_since_last_return": lambda r: (
        "first return"
        if r["days_since_last_return"] < 0
        else f"{r['days_since_last_return']:.0f} days since the last return"
    ),
    "same_group_returns_before": lambda r: (
        f"{r['same_group_returns_before']:.0f} earlier returns in the same category"
    ),
    "distinct_groups_returned_before": lambda r: (
        f"has returned items from {r['distinct_groups_returned_before']:.0f} categories"
    ),
    "used_inspections_before": lambda r: (
        f"{r['used_inspections_before']:.0f} earlier returns came back used"
    ),
    "mismatch_inspections_before": lambda r: (
        f"{r['mismatch_inspections_before']:.0f} earlier returns contained a different item"
    ),
    "not_received_before": lambda r: (
        f"{r['not_received_before']:.0f} earlier returns never reached the warehouse"
    ),
    "signup_to_first_order_days": lambda r: (
        f"first order came {r['signup_to_first_order_days']:.0f} days after signing up"
    ),
    "orders_per_30d": lambda r: f"{r['orders_per_30d']:.1f} orders per month",
    "price": lambda r: f"item price R$ {r['price']:,.2f}",
    "freight_value": lambda r: f"freight R$ {r['freight_value']:,.2f}",
    "freight_share": lambda r: f"freight is {r['freight_share']:.0%} of the refund",
    "items_in_order": lambda r: f"{r['items_in_order']:.0f} items in the order",
    "payment_installments": lambda r: f"paid in {r['payment_installments']:.0f} installments",
    "is_late": lambda r: "delivery was late" if r["is_late"] else "delivery was on time",
    "delivery_days": lambda r: f"delivery took {r['delivery_days']:.0f} days",
    "days_vs_estimate": lambda r: f"delivered {r['days_vs_estimate']:+.0f} days vs the estimate",
    "reason_text_words": lambda r: f"reason text has {r['reason_text_words']:.0f} words",
    "product_photos_qty": lambda r: f"product listing has {r['product_photos_qty']:.0f} photos",
    "product_weight_g": lambda r: f"product weighs {r['product_weight_g']:,.0f} g",
    "reason": lambda r: f"stated reason: {r['reason']}",
    "category_group": lambda r: f"category: {r['category_group']}",
    "payment_type": lambda r: f"paid by {r['payment_type']}",
}


_ONE = re.compile(r"(?<![\d.])1 (earlier )?(day|return|order|item|photo|installment|word)s\b")


def _singular(text: str) -> str:
    """'1 earlier returns' -> '1 earlier return', '1 days' -> '1 day'."""
    return _ONE.sub(r"1 \1\2", text).replace("1 categories", "1 category")


def describe(feature: str, row: pd.Series) -> str:
    value = row[feature]
    if pd.isna(value):
        return f"{feature} is missing"
    if feature not in REASON_TEXT:
        return f"{feature} = {value}"
    return _singular(REASON_TEXT[feature](row))


def reason_codes(
    rows: pd.DataFrame, contributions: np.ndarray, features: list[str], top_k: int = 3
) -> list[list[str]]:
    """For each row, the top_k features that pushed its risk up the most, as sentences.

    `contributions` is a Candidate's SHAP output: one column per feature plus
    the base value in the last column.
    """
    out: list[list[str]] = []
    contrib = contributions[:, : len(features)]
    for i, (_, row) in enumerate(rows.iterrows()):
        order = np.argsort(-contrib[i])
        out.append([describe(features[j], row) for j in order[:top_k] if contrib[i, j] > 0])
    return out


def global_importance(contributions: np.ndarray, features: list[str]) -> pd.DataFrame:
    """Mean absolute SHAP value per feature: how much each feature moves scores overall."""
    mean_abs = np.abs(contributions[:, : len(features)]).mean(axis=0)
    return (
        pd.DataFrame({"feature": features, "mean_abs_shap": mean_abs})
        .sort_values("mean_abs_shap", ascending=False)
        .reset_index(drop=True)
    )
