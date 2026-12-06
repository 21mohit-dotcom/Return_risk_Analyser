"""Turn a customer's history plus the return being requested into model features.

This is the "training/serving skew" guard. Instead of re-writing the feature
formulas for the API (and risking a tiny difference, which silently ruins a model),
we call the very same `build_model_frame` that built the training data, on a tiny
table that holds just this customer's rows plus the new return.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pandas as pd
from returnguard_ml.model.dataset import MODEL_FEATURES, build_model_frame
from returnguard_ml.scoring.rules import ReturnContext

from app.ml.history import History, Record

NEW_RETURN_ID = -1  # placeholder id while a return is scored before it is saved


@dataclass(frozen=True)
class NewReturn:
    """What the shop knows at the moment the customer asks to return an item."""

    customer_id: int
    order_id: str
    item_seq: int
    product_id: str
    category_group: str
    requested_at: datetime
    days_to_return: int
    reason: str
    reason_text: str
    refund_amount: float
    return_id: int = NEW_RETURN_ID

    def as_record(self) -> Record:
        return {
            "return_id": self.return_id,
            "order_id": self.order_id,
            "order_item_id": self.item_seq,
            "customer_id": self.customer_id,
            "product_id": self.product_id,
            "category_group": self.category_group,
            "requested_at": self.requested_at.isoformat(),
            "days_to_return": self.days_to_return,
            "reason": self.reason,
            "reason_text": self.reason_text,
            "refund_amount": self.refund_amount,
            # Not inspected yet: the item is still with the customer.
            "inspection_result": None,
            "inspected_at": None,
            "fraud_pattern": "unknown",
            "is_fraud": 0,
        }


_COLUMNS = {
    "customers": ["customer_id", "signup_date"],
    "orders": [
        "order_id",
        "customer_id",
        "purchased_at",
        "delivered_at",
        "estimated_delivery_at",
        "is_late",
        "payment_type",
        "payment_installments",
        "review_score",
    ],
    "order_items": ["order_id", "order_item_id", "product_id", "price", "freight_value"],
    "products": ["product_id", "product_weight_g", "product_photos_qty"],
}


_DATETIMES = {
    "customers": ("signup_date",),
    "orders": ("purchased_at", "delivered_at", "estimated_delivery_at"),
    "returns": ("requested_at", "inspected_at"),
}


def history_tables(history: History) -> dict[str, pd.DataFrame]:
    """Rows -> pandas tables with the same columns the CSVs have."""
    tables = {
        name: pd.DataFrame(history.get(name, []), columns=cols) for name, cols in _COLUMNS.items()
    }
    tables["returns"] = pd.DataFrame(history.get("returns", []))
    # Missing numbers arrive as None; the CSV reader would have made them NaN floats.
    for col in ("payment_installments", "review_score"):
        tables["orders"][col] = pd.to_numeric(tables["orders"][col], errors="coerce")
    for col in ("product_weight_g", "product_photos_qty"):
        tables["products"][col] = pd.to_numeric(tables["products"][col], errors="coerce")
    # Parse timestamps here, whatever text form they came in ("2018-01-02 10:00:00" from
    # a CSV, "2018-01-02T10:00:00" from isoformat), so mixed forms can never break parsing.
    for name, cols in _DATETIMES.items():
        for col in cols:
            if col in tables[name]:
                tables[name][col] = pd.to_datetime(tables[name][col], format="ISO8601")
    return tables


def build_features(history: History, new_return: NewReturn) -> pd.DataFrame:
    """One row: every model feature (plus identifiers) for `new_return`.

    History rows from after the request time, and the return itself if it was
    already saved, are handled by the training code's own point-in-time rules.
    """
    others = [r for r in history.get("returns", []) if r["return_id"] != new_return.return_id]
    tables = history_tables({**history, "returns": [*others, new_return.as_record()]})
    frame = build_model_frame(tables)
    return frame[frame["return_id"] == new_return.return_id].reset_index(drop=True)


def feature_snapshot(row: pd.Series) -> dict[str, Any]:
    """The model features of one row as JSON-friendly values, for the audit trail."""
    out: dict[str, Any] = {}
    for name in MODEL_FEATURES:
        value = row[name]
        if pd.isna(value):
            out[name] = None
        elif isinstance(value, str):
            out[name] = value
        else:
            out[name] = round(float(value), 4)
    return out


def rule_context(row: pd.Series) -> ReturnContext:
    """The same row in the shape the rule baseline (the fallback scorer) reads."""

    def num(name: str) -> float:
        v = row[name]
        return 0.0 if pd.isna(v) else float(v)

    return ReturnContext(
        orders_before=int(num("orders_before")),
        returns_before=int(num("returns_before")),
        vague_reasons_before=int(num("vague_reasons_before")),
        fast_returns_before=int(num("fast_returns_before")),
        low_rating_returns_before=int(num("low_rating_returns_before")),
        suspicious_inspections_before=int(num("suspicious_inspections_before")),
        account_age_days=int(num("account_age_days")),
        days_to_return=int(num("days_to_return")),
        refund_amount=num("refund_amount"),
        is_vague_reason=bool(num("is_vague_reason")),
        is_high_risk_category=bool(num("is_high_risk_category")),
    )
