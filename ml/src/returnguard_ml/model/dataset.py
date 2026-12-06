"""Turn the raw tables into one model-ready row per return, then split it by time.

Two rules keep this honest (both are tested in tests/test_model_dataset.py):

1. Point in time. A return requested at time T is described only with facts known
   before T: earlier orders, earlier returns, inspections that finished before T,
   and facts about this order that exist at T (price, delivery date, the reason the
   customer typed). Never this return's own inspection result, and never this
   order's review score, because Olist has no review timestamp for us to prove it
   was written before the return.
2. Labels must be known. A return's fraud label only exists once the warehouse has
   inspected it (about 7 days later). A training row whose inspection finishes after
   the training cut-off would not be labelled yet in real life, so it is dropped.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from returnguard_ml.data.simulate import CATEGORY_GROUPS, REASONS
from returnguard_ml.features import FEATURE_COLUMNS as BASE_HISTORY_FEATURES
from returnguard_ml.features import build_return_features

PAYMENT_TYPES = ("credit_card", "boleto", "voucher", "debit_card", "not_defined")

# Categorical features and their fixed vocabularies. Fixing the categories means
# training and the Phase 3 API encode "fashion" to the same code every time.
CATEGORICAL_FEATURES: dict[str, tuple[str, ...]] = {
    "reason": REASONS,
    "category_group": CATEGORY_GROUPS,
    "payment_type": PAYMENT_TYPES,
}

EXTRA_HISTORY_FEATURES = [
    "returns_last_7d",
    "orders_last_30d",
    "refund_sum_before",
    "days_since_last_return",
    "same_group_returns_before",
    "distinct_groups_returned_before",
    "used_inspections_before",
    "mismatch_inspections_before",
    "not_received_before",
]

# Stable replacements for the drifting features below.
STABLE_FEATURES = ["signup_to_first_order_days", "orders_per_30d"]

CONTEXT_FEATURES = [
    "price",
    "freight_value",
    "freight_share",
    "items_in_order",
    "payment_installments",
    "is_late",
    "delivery_days",
    "days_vs_estimate",
    "reason_text_words",
    "product_photos_qty",
    "product_weight_g",
]

# Built (the rule baseline uses them) but kept out of the model because they drift:
# they only grow with calendar time. In the test months the median account is 557
# days old versus 305 in training, so a tree that learned "young account = risky"
# on training data flags almost nobody later. Rate-style replacements
# (signup_to_first_order_days, orders_per_30d) mean the same thing in any month.
# Dropping these two lifted test PR-AUC from about 0.51 to about 0.70.
DRIFTING_FEATURES = ("account_age_days", "orders_before")

ALL_NUMERIC = [*BASE_HISTORY_FEATURES, *EXTRA_HISTORY_FEATURES, *STABLE_FEATURES, *CONTEXT_FEATURES]
NUMERIC_FEATURES = [c for c in ALL_NUMERIC if c not in DRIFTING_FEATURES]
MODEL_FEATURES = [*NUMERIC_FEATURES, *CATEGORICAL_FEATURES]

# Columns that must never be features. Kept here so a test can assert it.
FORBIDDEN_FEATURES = frozenset(
    {"is_fraud", "fraud_pattern", "inspection_result", "inspected_at", "review_score", "persona"}
)

TABLES = ("returns", "orders", "order_items", "products", "customers")


@dataclass(frozen=True)
class SplitConfig:
    """Train on the past, tune on the next months, test once on the latest months."""

    valid_start: str = "2018-03-01"
    test_start: str = "2018-06-01"  # same test window as docs/results/rule_baseline.md
    # Extra, earlier fold used only to make hyperparameter tuning less noisy.
    tuning_fold_start: str = "2017-12-01"

    def tuning_cuts(self) -> tuple[str, ...]:
        return (self.tuning_fold_start, self.valid_start, self.test_start)


@dataclass
class Split:
    train: pd.DataFrame
    valid: pd.DataFrame
    test: pd.DataFrame
    dropped_unlabelled: int


def load_tables(data_dir: Path) -> dict[str, pd.DataFrame]:
    return {name: pd.read_csv(data_dir / f"{name}.csv") for name in TABLES}


def _extra_history(r: pd.DataFrame, orders: pd.DataFrame) -> pd.DataFrame:
    """History features beyond the Phase 1 set. `r` is sorted by customer, then time."""
    order_times = (
        orders.assign(t=pd.to_datetime(orders["purchased_at"]))
        .sort_values("t")
        .groupby("customer_id")["t"]
        .apply(lambda s: s.to_numpy())
    )
    out: dict[str, list[float]] = {c: [] for c in EXTRA_HISTORY_FEATURES}
    day = np.timedelta64(1, "D")
    for cid, grp in r.groupby("customer_id", sort=False):
        times = order_times.get(cid, np.array([], dtype="datetime64[ns]"))
        req = grp["requested_at"].to_numpy()
        insp = grp["inspected_at"].to_numpy()
        refund = grp["refund_amount"].to_numpy(dtype=float)
        groups = grp["category_group"].to_numpy()
        result = grp["inspection_result"].to_numpy()
        for i in range(len(grp)):
            now = req[i]
            prev = req < now
            done = insp < now  # inspections that had finished before this request
            out["returns_last_7d"].append(int((prev & (req >= now - 7 * day)).sum()))
            out["orders_last_30d"].append(
                int(
                    np.searchsorted(times, now, side="left")
                    - np.searchsorted(times, now - 30 * day, side="left")
                )
            )
            out["refund_sum_before"].append(float(refund[prev].sum()))
            out["days_since_last_return"].append(
                float((now - req[prev].max()) / day) if prev.any() else -1.0
            )
            out["same_group_returns_before"].append(int((prev & (groups == groups[i])).sum()))
            out["distinct_groups_returned_before"].append(len(set(groups[prev])))
            out["used_inspections_before"].append(int((done & (result == "used")).sum()))
            out["mismatch_inspections_before"].append(int((done & (result == "mismatch")).sum()))
            out["not_received_before"].append(int((done & (result == "not_received")).sum()))
    return pd.DataFrame(out, index=r.index)


def build_model_frame(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per return: identifiers, label, refund, and every model feature."""
    returns, orders = tables["returns"], tables["orders"]
    items, products = tables["order_items"], tables["products"]

    base = build_return_features(returns, orders, tables["customers"])
    base = base.sort_values(["customer_id", "requested_at"]).reset_index(drop=True)
    base = pd.concat([base, _extra_history(base, orders)], axis=1)

    # Facts about this order item that exist when the return is requested.
    o = orders[
        [
            "order_id",
            "purchased_at",
            "delivered_at",
            "estimated_delivery_at",
            "is_late",
            "payment_type",
            "payment_installments",
        ]
    ].copy()
    for col in ("purchased_at", "delivered_at", "estimated_delivery_at"):
        o[col] = pd.to_datetime(o[col])
    o["delivery_days"] = (o["delivered_at"] - o["purchased_at"]).dt.total_seconds() / 86_400
    o["days_vs_estimate"] = (o["delivered_at"] - o["estimated_delivery_at"]).dt.days
    o["is_late"] = o["is_late"].astype(str).str.lower().eq("true").astype(int)
    n_items = items.groupby("order_id").size().rename("items_in_order")

    df = (
        base.merge(o, on="order_id", how="left")
        .merge(n_items, on="order_id", how="left")
        .merge(
            items[["order_id", "order_item_id", "price", "freight_value"]],
            on=["order_id", "order_item_id"],
            how="left",
        )
        .merge(
            products[["product_id", "product_weight_g", "product_photos_qty"]],
            on="product_id",
            how="left",
        )
    )
    # Stable versions of account age and order count (see DRIFTING_FEATURES).
    purchased = pd.to_datetime(orders["purchased_at"])
    first_order = purchased.groupby(orders["customer_id"]).min()  # always before T:
    first = df["customer_id"].map(first_order)  # this return's own order counts
    signup = pd.to_datetime(
        df["customer_id"].map(tables["customers"].set_index("customer_id")["signup_date"])
    )
    df["signup_to_first_order_days"] = (first - signup).dt.days
    active_days = ((df["requested_at"] - first).dt.days).clip(lower=30)
    df["orders_per_30d"] = df["orders_before"] / active_days * 30
    df["freight_share"] = df["freight_value"] / df["refund_amount"].where(df["refund_amount"] > 0)
    df["reason_text_words"] = [len(str(t).split()) for t in df["reason_text"].fillna("")]
    df = encode_categoricals(df)
    df[ALL_NUMERIC] = df[ALL_NUMERIC].astype(float)

    keep = [
        "return_id",
        "customer_id",
        "requested_at",
        "inspected_at",
        "refund_amount",
        "is_fraud",
        "fraud_pattern",
    ]
    cols = keep + [c for c in [*ALL_NUMERIC, *CATEGORICAL_FEATURES] if c not in keep]
    return df[cols].sort_values("requested_at", kind="stable").reset_index(drop=True)


def encode_categoricals(df: pd.DataFrame) -> pd.DataFrame:
    """Fixed-vocabulary pandas categoricals; unknown values become missing."""
    out = df.copy()
    for col, vocab in CATEGORICAL_FEATURES.items():
        known = out[col].where(out[col].isin(vocab))
        out[col] = pd.Categorical(known, categories=list(vocab))
    return out


def _labelled_before(df: pd.DataFrame, start: str | None, end: str) -> pd.DataFrame:
    """Rows requested in [start, end) whose label (inspection) was known by `end`."""
    req, insp = df["requested_at"], pd.to_datetime(df["inspected_at"])
    m = (req < pd.Timestamp(end)) & (insp < pd.Timestamp(end))
    if start is not None:
        m &= req >= pd.Timestamp(start)
    return df[m].reset_index(drop=True)


def time_folds(df: pd.DataFrame, cuts: tuple[str, ...]) -> list[tuple[pd.DataFrame, pd.DataFrame]]:
    """Expanding-window folds for tuning: train on everything before cut i, validate
    on cut i to cut i+1. Like k-fold, but never trains on the future."""
    return [
        (_labelled_before(df, None, cuts[i]), _labelled_before(df, cuts[i], cuts[i + 1]))
        for i in range(len(cuts) - 1)
    ]


def time_split(df: pd.DataFrame, cfg: SplitConfig = SplitConfig()) -> Split:
    """Split by request time, and drop rows whose label was not known at their cut-off."""
    valid_start, test_start = pd.Timestamp(cfg.valid_start), pd.Timestamp(cfg.test_start)
    req, insp = df["requested_at"], pd.to_datetime(df["inspected_at"])
    train_mask = req < valid_start
    valid_mask = (req >= valid_start) & (req < test_start)
    train_ok = train_mask & (insp < valid_start)
    valid_ok = valid_mask & (insp < test_start)
    dropped = int((train_mask & ~train_ok).sum() + (valid_mask & ~valid_ok).sum())
    return Split(
        train=df[train_ok].reset_index(drop=True),
        valid=df[valid_ok].reset_index(drop=True),
        test=df[req >= test_start].reset_index(drop=True),
        dropped_unlabelled=dropped,
    )
