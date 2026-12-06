import numpy as np
import pandas as pd

from returnguard_ml.model.dataset import MODEL_FEATURES
from returnguard_ml.model.explain import REASON_TEXT, describe, global_importance, reason_codes


def test_every_model_feature_has_wording() -> None:
    assert set(MODEL_FEATURES) <= set(REASON_TEXT)


def test_reason_codes_pick_the_biggest_positive_pushes() -> None:
    features = ["days_to_return", "is_vague_reason", "refund_amount"]
    rows = pd.DataFrame(
        {"days_to_return": [1, 20], "is_vague_reason": [1, 0], "refund_amount": [50.0, 10.0]}
    )
    contrib = np.array(
        [
            [0.9, 0.4, -0.2, -2.0],  # last column is the base value
            [-0.5, -0.1, -0.3, -2.0],
        ]
    )
    reasons = reason_codes(rows, contrib, features, top_k=2)
    assert reasons[0] == ["returned 1 day after delivery", "reason text is vague"]
    assert reasons[1] == []  # nothing pushed the second return up


def test_missing_values_are_described() -> None:
    row = pd.Series({"product_photos_qty": np.nan, "custom": "x"})
    assert describe("product_photos_qty", row) == "product_photos_qty is missing"
    assert describe("custom", row) == "custom = x"


def test_global_importance_is_sorted() -> None:
    contrib = np.array([[0.1, -0.5, 0.0], [0.1, 0.3, 0.0]])
    imp = global_importance(contrib, ["a", "b"])
    assert imp["feature"].tolist() == ["b", "a"]
    assert imp["mean_abs_shap"].iloc[0] == 0.4


def test_singular_wording() -> None:
    row = pd.Series({"suspicious_inspections_before": 1.0, "returns_before": 11.0})
    assert describe("suspicious_inspections_before", row) == "1 earlier return failed inspection"
    assert describe("returns_before", row) == "11 earlier returns"
