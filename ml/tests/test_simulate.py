from pathlib import Path

import pandas as pd
import pytest

from returnguard_ml.data.simulate import (
    ABUSER_PERSONAS,
    INSPECTION_RESULTS,
    REASONS,
    SimConfig,
    SimulatedData,
    category_group,
    load_olist,
    save,
    simulate,
)

CFG = SimConfig(seed=7, n_customers=120)


@pytest.fixture(scope="module")
def data(fake_olist_dir: Path) -> SimulatedData:
    return simulate(load_olist(fake_olist_dir, CFG), CFG)


def test_category_group_mapping() -> None:
    assert category_group("fashion_shoes") == "fashion"
    assert category_group("telephony") == "electronics"
    assert category_group("health_beauty") == "beauty"
    assert category_group("bed_bath_table") == "home"
    assert category_group("toys") == "other"
    assert category_group(float("nan")) == "other"


def test_every_real_order_is_kept_and_owned(data: SimulatedData) -> None:
    assert len(data.orders) == 600
    assert data.orders["order_id"].is_unique
    assert set(data.orders["customer_id"]) <= set(data.customers["customer_id"])


def test_customers_repeat_buy(data: SimulatedData) -> None:
    per_customer = data.orders.groupby("customer_id").size()
    assert (per_customer > 1).mean() > 0.5


def test_customer_lives_in_the_order_state(data: SimulatedData, fake_olist_dir: Path) -> None:
    olist = pd.read_csv(fake_olist_dir / "olist_customers_dataset.csv")
    real_state = data.orders["olist_customer_id"].map(
        olist.set_index("customer_id")["customer_state"]
    )
    sim_state = data.orders["customer_id"].map(data.customers.set_index("customer_id")["state"])
    assert (real_state == sim_state).all()


def test_signup_is_before_first_order(data: SimulatedData) -> None:
    first = pd.to_datetime(data.orders.groupby("customer_id")["purchased_at"].min())
    signup = pd.to_datetime(data.customers.set_index("customer_id")["signup_date"])
    assert (signup.loc[first.index] < first).all()


def test_returns_are_valid(data: SimulatedData) -> None:
    r = data.returns
    assert len(r) > 0
    assert r["return_id"].is_unique
    assert set(r["reason"]) <= set(REASONS)
    assert set(r["inspection_result"]) <= set(INSPECTION_RESULTS)
    assert set(r["is_fraud"]) <= {0, 1}
    assert (r["days_to_return"] >= 1).all()
    assert (r["refund_amount"] > 0).all()
    delivered = data.orders.set_index("order_id")
    assert (delivered.loc[r["order_id"], "status"] == "delivered").all()
    delivered_at = pd.to_datetime(delivered.loc[r["order_id"], "delivered_at"]).to_numpy()
    assert (pd.to_datetime(r["requested_at"]).to_numpy() > delivered_at).all()


def test_fraud_patterns_only_come_from_abusers(data: SimulatedData) -> None:
    persona = data.returns["customer_id"].map(data.customers.set_index("customer_id")["persona"])
    schemed = data.returns["fraud_pattern"] != "none"
    assert persona[schemed].isin(ABUSER_PERSONAS).all()


def test_same_seed_same_data(fake_olist_dir: Path) -> None:
    a = simulate(load_olist(fake_olist_dir, CFG), CFG)
    b = simulate(load_olist(fake_olist_dir, CFG), CFG)
    pd.testing.assert_frame_equal(a.returns, b.returns)
    pd.testing.assert_frame_equal(a.customers, b.customers)


def test_save_writes_all_tables(data: SimulatedData, tmp_path: Path) -> None:
    save(data, tmp_path)
    for name in ["customers", "products", "sellers", "orders", "order_items", "returns"]:
        assert (tmp_path / f"{name}.csv").exists()
