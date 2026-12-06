import pandas as pd
import pytest

from returnguard_ml.model.dataset import (
    DRIFTING_FEATURES,
    FORBIDDEN_FEATURES,
    MODEL_FEATURES,
    SplitConfig,
    build_model_frame,
    encode_categoricals,
    time_folds,
    time_split,
)


def _tables() -> dict[str, pd.DataFrame]:
    """One customer, three returns. R1 fails inspection a week after it is requested."""
    base = {"customer_id": "C1", "product_id": "p1", "order_item_id": 1, "category_group":
            "fashion", "reason": "size_issue", "is_fraud": 0, "fraud_pattern": "none"}  # fmt: skip
    returns = pd.DataFrame(
        [
            {**base, "return_id": "R1", "order_id": "o1", "requested_at": "2017-03-02",
             "inspected_at": "2017-03-09", "days_to_return": 1, "reason_text": "bad",
             "inspection_result": "used", "refund_amount": 100.0},
            {**base, "return_id": "R2", "order_id": "o2", "requested_at": "2017-03-05",
             "inspected_at": "2017-03-12", "days_to_return": 2, "reason_text": "Too big",
             "inspection_result": "ok", "refund_amount": 50.0},
            {**base, "return_id": "R3", "order_id": "o3", "requested_at": "2017-04-10",
             "inspected_at": "2017-04-17", "days_to_return": 9, "reason_text": "",
             "inspection_result": "mismatch", "refund_amount": 30.0, "category_group": "home"},
        ]
    )  # fmt: skip
    orders = pd.DataFrame(
        {
            "order_id": ["o1", "o2", "o3", "o4"],
            "customer_id": ["C1"] * 4,
            "purchased_at": ["2017-02-20", "2017-02-25", "2017-04-01", "2017-05-01"],
            "delivered_at": ["2017-03-01", "2017-03-03", "2017-04-01", "2017-05-05"],
            "estimated_delivery_at": ["2017-03-05", "2017-03-01", "2017-04-03", "2017-05-09"],
            "is_late": [False, True, False, False],
            "payment_type": ["credit_card", "boleto", "voucher", "credit_card"],
            "payment_installments": [1, 2, 3, 1],
            "review_score": [1, 5, 2, 5],
        }
    )
    items = pd.DataFrame(
        {
            "order_id": ["o1", "o2", "o3", "o3", "o4"],
            "order_item_id": [1, 1, 1, 2, 1],
            "price": [90.0, 40.0, 20.0, 5.0, 10.0],
            "freight_value": [10.0, 10.0, 10.0, 1.0, 1.0],
        }
    )
    products = pd.DataFrame({"product_id": ["p1"], "product_weight_g": [300.0],
                             "product_photos_qty": [2.0]})  # fmt: skip
    customers = pd.DataFrame({"customer_id": ["C1"], "signup_date": ["2017-02-10"]})
    return {"returns": returns, "orders": orders, "order_items": items, "products": products,
            "customers": customers}  # fmt: skip


@pytest.fixture
def frame() -> pd.DataFrame:
    return build_model_frame(_tables()).set_index("return_id")


def test_no_label_or_future_columns_are_features() -> None:
    assert not FORBIDDEN_FEATURES & set(MODEL_FEATURES)
    assert not set(DRIFTING_FEATURES) & set(MODEL_FEATURES)
    assert len(MODEL_FEATURES) == len(set(MODEL_FEATURES))


def test_frame_has_every_feature_and_one_row_per_return(frame: pd.DataFrame) -> None:
    assert len(frame) == 3
    assert set(MODEL_FEATURES) <= set(frame.columns)


def test_history_only_counts_finished_inspections(frame: pd.DataFrame) -> None:
    # R1 came back "used" on 03-09: unknown when R2 was requested (03-05), known by R3.
    assert frame.loc["R2", "used_inspections_before"] == 0
    assert frame.loc["R3", "used_inspections_before"] == 1
    # R3's own "mismatch" result is never visible to R3.
    assert frame.loc["R3", "mismatch_inspections_before"] == 0


def test_extra_history_features(frame: pd.DataFrame) -> None:
    assert frame.loc["R1", "days_since_last_return"] == -1
    assert frame.loc["R2", "days_since_last_return"] == pytest.approx(3.0)
    assert frame.loc["R2", "returns_last_7d"] == 1
    assert frame.loc["R3", "refund_sum_before"] == pytest.approx(150.0)
    assert frame.loc["R3", "same_group_returns_before"] == 0  # R3 is home, earlier were fashion
    assert frame.loc["R3", "distinct_groups_returned_before"] == 1
    assert frame.loc["R3", "orders_last_30d"] == 1  # only o3; o4 is in the future


def test_order_context_features(frame: pd.DataFrame) -> None:
    assert frame.loc["R2", "is_late"] == 1
    assert frame.loc["R1", "days_vs_estimate"] == -4
    assert frame.loc["R3", "items_in_order"] == 2
    assert frame.loc["R1", "freight_share"] == pytest.approx(0.1)
    assert frame.loc["R2", "reason_text_words"] == 2
    assert frame.loc["R1", "signup_to_first_order_days"] == 10
    assert str(frame.loc["R3", "payment_type"]) == "voucher"


def test_unknown_category_becomes_missing() -> None:
    df = encode_categoricals(pd.DataFrame({"reason": ["size_issue", "aliens"],
                                           "category_group": ["home", "home"],
                                           "payment_type": ["pix", "boleto"]}))  # fmt: skip
    assert df["reason"].isna().tolist() == [False, True]
    assert df["payment_type"].isna().tolist() == [True, False]


def _timeline() -> pd.DataFrame:
    days = pd.date_range("2017-11-01", "2018-08-31", freq="D")
    return pd.DataFrame(
        {"requested_at": days, "inspected_at": days + pd.Timedelta(days=7), "is_fraud": 0}
    )


def test_time_split_is_ordered_and_drops_unlabelled_rows() -> None:
    df = _timeline()
    cfg = SplitConfig()
    s = time_split(df, cfg)
    assert s.train["requested_at"].max() < s.valid["requested_at"].min()
    assert s.valid["requested_at"].max() < s.test["requested_at"].min()
    # Labels of the last 7 days before each cut-off were not known yet.
    assert (pd.to_datetime(s.train["inspected_at"]) < pd.Timestamp(cfg.valid_start)).all()
    assert (pd.to_datetime(s.valid["inspected_at"]) < pd.Timestamp(cfg.test_start)).all()
    assert s.dropped_unlabelled == 14
    assert len(s.train) + len(s.valid) + len(s.test) + 14 == len(df)


def test_time_folds_never_train_on_the_future() -> None:
    folds = time_folds(_timeline(), SplitConfig().tuning_cuts())
    assert len(folds) == 2
    for train, valid in folds:
        assert pd.to_datetime(train["inspected_at"]).max() < valid["requested_at"].min()
    assert len(folds[1][0]) > len(folds[0][0])  # expanding window
