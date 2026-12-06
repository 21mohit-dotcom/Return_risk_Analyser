"""The most important test of Phase 3: serving features == training features.

If the API computed even one feature differently from training ("training/serving
skew"), the model would quietly make worse decisions in production while every
offline metric still looked fine. Here we score stored returns through the API's
path (one customer's history, from Postgres or from memory) and compare every
feature with the training pipeline's output for the same return.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from returnguard_ml.model.dataset import MODEL_FEATURES, build_model_frame, load_tables

from app.db.seed import code_to_int
from app.db.session import engine
from app.ml.features import NewReturn, build_features
from app.ml.history import History, load_history


def _training_frame(dataset_dir: Path) -> pd.DataFrame:
    frame = build_model_frame(load_tables(dataset_dir))
    frame["return_id"] = frame["return_id"].map(code_to_int)
    frame["customer_id"] = frame["customer_id"].map(code_to_int)
    return frame.set_index("return_id")


def training_row(training: pd.DataFrame, return_id: object) -> pd.Series:
    row = training.loc[int(str(return_id))]
    assert isinstance(row, pd.Series)
    return row


def _as_new_return(r: dict[str, object]) -> NewReturn:
    return NewReturn(
        customer_id=int(r["customer_id"]),  # type: ignore[call-overload]
        order_id=str(r["order_id"]),
        item_seq=int(r["order_item_id"]),  # type: ignore[call-overload]
        product_id=str(r["product_id"]),
        category_group=str(r["category_group"]),
        requested_at=datetime.fromisoformat(str(r["requested_at"])),
        days_to_return=int(r["days_to_return"]),  # type: ignore[call-overload]
        reason=str(r["reason"]),
        reason_text=str(r["reason_text"]) if r["reason_text"] is not None else "",
        refund_amount=float(r["refund_amount"]),  # type: ignore[arg-type]
        return_id=int(r["return_id"]),  # type: ignore[call-overload]
    )


def _assert_same(serving: pd.Series, training: pd.Series) -> None:
    for name in MODEL_FEATURES:
        a, b = serving[name], training[name]
        if pd.isna(a) or pd.isna(b):
            assert pd.isna(a) and pd.isna(b), name
        elif isinstance(a, str) or isinstance(b, str):
            assert str(a) == str(b), name
        else:
            assert np.isclose(float(a), float(b), rtol=1e-9, atol=1e-9), (name, a, b)


def _history_from_csv(dataset_dir: Path, customer_code: str) -> History:
    """One customer's rows straight from the CSVs, shaped like load_history's output."""
    t = {
        name: pd.read_csv(dataset_dir / f"{name}.csv", keep_default_na=False)
        for name in ("customers", "orders", "order_items", "products", "returns")
    }
    orders = t["orders"][t["orders"]["customer_id"] == customer_code]
    items = t["order_items"][t["order_items"]["order_id"].isin(orders["order_id"])]
    products = t["products"][t["products"]["product_id"].isin(items["product_id"])]
    returns = t["returns"][t["returns"]["customer_id"] == customer_code]

    def rows(df: pd.DataFrame) -> list[dict[str, object]]:
        out = []
        for r in df.to_dict("records"):
            row = {str(k): (None if v == "" else v) for k, v in r.items()}
            for key in ("customer_id", "return_id"):  # "C000005" -> 5, like the database
                if key in row:
                    row[key] = code_to_int(str(row[key]))
            out.append(row)
        return out

    return {
        "customers": rows(t["customers"][t["customers"]["customer_id"] == customer_code]),
        "orders": rows(orders),
        "order_items": rows(items),
        "products": rows(products),
        "returns": rows(returns),
    }


def test_serving_features_match_training_in_memory(dataset_dir: Path) -> None:
    training = _training_frame(dataset_dir)
    checked = 0
    for code in ("C000005", "C000010", "C000003"):
        history = _history_from_csv(dataset_dir, code)
        for r in history["returns"]:
            row = build_features(history, _as_new_return(r)).iloc[0]
            _assert_same(row, training_row(training, r["return_id"]))
            checked += 1
    assert checked >= 5


@pytest.mark.integration
def test_serving_features_from_postgres_match_training(seeded_db: Path) -> None:
    training = _training_frame(seeded_db)
    checked = 0
    with engine.connect() as conn:
        for customer_id in (5, 10, 15, 20, 3):
            history = load_history(conn, customer_id)
            for r in history["returns"]:
                row = build_features(history, _as_new_return(r)).iloc[0]
                _assert_same(row, training_row(training, r["return_id"]))
                checked += 1
    assert checked >= 10
