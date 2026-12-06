"""The seed loader: pure parsing helpers (unit) and a full load into Postgres (integration)."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.db.seed import code_to_int, opt_int, seed, to_bool

BACKEND_DIR = Path(__file__).resolve().parents[1]

CSVS = {
    "customers.csv": (
        "customer_id,name,email,city,state,persona,signup_date,payment_pref\n"
        "C000001,Ana Souza,c000001@example.com,sao paulo,SP,honest,2016-12-01,credit_card\n"
        "C000002,Joao Lima,c000002@example.com,rio de janeiro,RJ,wardrobing,2017-02-20,boleto\n"
    ),
    "products.csv": (
        "product_id,category,category_group,product_weight_g,product_photos_qty\n"
        "p1,fashion_shoes,fashion,500.0,2.0\n"
        "p2,telephony,electronics,,\n"
    ),
    "sellers.csv": (
        "seller_id,seller_zip_code_prefix,seller_city,seller_state\ns1,1000,sao paulo,SP\n"
    ),
    "orders.csv": (
        "order_id,customer_id,olist_customer_id,purchased_at,delivered_at,estimated_delivery_at,"
        "status,is_late,payment_type,payment_installments,review_score\n"
        "o1,C000001,x1,2017-03-01 10:00:00,2017-03-05 12:00:00,2017-03-10 00:00:00,"
        "delivered,False,credit_card,3.0,5.0\n"
        "o2,C000002,x2,2017-03-02 10:00:00,,2017-03-12 00:00:00,canceled,False,,,\n"
    ),
    "order_items.csv": (
        "order_id,order_item_id,product_id,seller_id,price,freight_value\n"
        "o1,1,p1,s1,120.50,10.00\n"
        "o1,2,p2,s1,80.00,5.00\n"
        "o2,1,p2,s1,99.90,7.50\n"
    ),
    "returns.csv": (
        "return_id,order_id,order_item_id,customer_id,product_id,category_group,requested_at,"
        "days_to_return,reason,reason_text,refund_amount,inspection_result,inspected_at,"
        "fraud_pattern,is_fraud\n"
        "R0000001,o1,2,C000001,p2,electronics,2017-03-07 09:00:00,2,defective,Arrived broken,"
        "85.0,damaged,2017-03-14 09:00:00,none,0\n"
    ),
}


def test_parsing_helpers() -> None:
    assert code_to_int("C000123") == 123
    assert opt_int("3.0") == 3
    assert opt_int("") is None
    assert to_bool("True")
    assert not to_bool("False")


@pytest.mark.integration
def test_seed_loads_every_table(tmp_path: Path) -> None:
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    for name, content in CSVS.items():
        (tmp_path / name).write_text(content, encoding="utf-8")

    counts = seed(tmp_path)
    assert counts["customers"] == 2
    assert counts["order_items"] == 3
    assert counts["returns"] == 1

    # Running twice replaces the data instead of duplicating it.
    assert seed(tmp_path) == counts

    from app.db.session import engine

    with engine.connect() as conn:
        item = conn.execute(
            text(
                "SELECT oi.seq, oi.order_id FROM returns r "
                "JOIN order_items oi ON oi.id = r.order_item_id"
            )
        ).one()
        assert tuple(item) == (2, "o1")
        label = conn.execute(text("SELECT is_fraud, fraud_pattern FROM sim_return_labels")).one()
        assert tuple(label) == (False, "none")
        persona = conn.execute(
            text("SELECT persona FROM sim_customer_personas WHERE customer_id = 2")
        ).scalar_one()
        assert persona == "wardrobing"
