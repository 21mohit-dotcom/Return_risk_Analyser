import pandas as pd
import pytest

from returnguard_ml.features import build_return_features, is_vague


def _returns() -> pd.DataFrame:
    base = {"category_group": "fashion", "refund_amount": 100.0, "reason": "size_issue",
            "is_fraud": 0, "fraud_pattern": "none"}  # fmt: skip
    rows = [
        # first return: fast, vague, its own inspection fails
        {"return_id": "R1", "order_id": "o1", "requested_at": "2017-03-02",
         "inspected_at": "2017-03-09", "days_to_return": 1, "reason_text": "bad",
         "inspection_result": "used"},
        # 3 days later: R1's inspection is NOT back yet
        {"return_id": "R2", "order_id": "o2", "requested_at": "2017-03-05",
         "inspected_at": "2017-03-12", "days_to_return": 2, "reason_text": "Too big",
         "inspection_result": "ok"},
        # a month later: both inspections are back
        {"return_id": "R3", "order_id": "o3", "requested_at": "2017-04-10",
         "inspected_at": "2017-04-17", "days_to_return": 9, "reason_text": "",
         "inspection_result": "ok"},
    ]  # fmt: skip
    df = pd.DataFrame([{**base, **r, "customer_id": "C1"} for r in rows])
    return df


def _orders() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "order_id": ["o1", "o2", "o3", "o4"],
            "customer_id": ["C1"] * 4,
            "purchased_at": ["2017-02-20", "2017-02-25", "2017-04-01", "2017-05-01"],
            "review_score": [1, 5, 2, 5],
        }
    )


@pytest.fixture
def feats() -> pd.DataFrame:
    customers = pd.DataFrame({"customer_id": ["C1"], "signup_date": ["2017-01-01"]})
    return build_return_features(_returns(), _orders(), customers).set_index("return_id")


def test_vague_reason_detection() -> None:
    assert is_vague("bad")
    assert is_vague("")
    assert is_vague(None)
    assert not is_vague("Screen has dead pixels")


def test_first_return_has_no_history(feats: pd.DataFrame) -> None:
    r1 = feats.loc["R1"]
    assert r1["returns_before"] == 0
    assert r1["orders_before"] == 2
    assert r1["suspicious_inspections_before"] == 0
    assert r1["avg_days_to_return_before"] == -1


def test_no_leakage_of_pending_inspection(feats: pd.DataFrame) -> None:
    # R1 failed inspection, but that result arrives after R2 is requested.
    assert feats.loc["R2", "suspicious_inspections_before"] == 0
    assert feats.loc["R3", "suspicious_inspections_before"] == 1


def test_future_orders_are_not_counted(feats: pd.DataFrame) -> None:
    # o4 is bought after every return, so it never counts.
    assert feats.loc["R3", "orders_before"] == 3
    assert feats.loc["R3", "returns_before"] == 2
    assert feats.loc["R3", "return_ratio"] == pytest.approx(2 / 3)


def test_history_aggregates(feats: pd.DataFrame) -> None:
    r3 = feats.loc["R3"]
    assert r3["vague_reasons_before"] == 1
    assert r3["fast_returns_before"] == 2
    assert r3["low_rating_returns_before"] == 1
    assert r3["avg_days_to_return_before"] == pytest.approx(1.5)
    assert r3["returns_last_30d"] == 0
    assert feats.loc["R2", "returns_last_30d"] == 1
    assert r3["account_age_days"] == 99
