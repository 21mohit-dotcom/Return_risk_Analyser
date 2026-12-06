"""A tiny fake Olist dataset (same columns, a few hundred rows) so tests run in seconds
without downloading anything."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

CATEGORIES = ["fashion_shoes", "telephony", "health_beauty", "bed_bath_table", "toys"]
STATES = ["SP", "RJ", "MG"]


def write_fake_olist(dest: Path, n_orders: int = 600, seed: int = 0) -> Path:
    rng = np.random.default_rng(seed)
    dest.mkdir(parents=True, exist_ok=True)
    n_products = 40
    products = pd.DataFrame(
        {
            "product_id": [f"p{i}" for i in range(n_products)],
            "product_category_name": [f"pt_{CATEGORIES[i % 5]}" for i in range(n_products)],
            "product_name_lenght": 40,
            "product_description_lenght": 300,
            "product_photos_qty": 2,
            "product_weight_g": 500,
            "product_length_cm": 20,
            "product_height_cm": 10,
            "product_width_cm": 15,
        }
    )
    translation = pd.DataFrame(
        {
            "product_category_name": [f"pt_{c}" for c in CATEGORIES],
            "product_category_name_english": CATEGORIES,
        }
    )
    purchased = pd.Timestamp("2017-01-05") + pd.to_timedelta(
        rng.integers(0, 600, n_orders), unit="D"
    )
    delivered = purchased + pd.to_timedelta(rng.integers(3, 20, n_orders), unit="D")
    status = np.where(rng.random(n_orders) < 0.95, "delivered", "canceled")
    orders = pd.DataFrame(
        {
            "order_id": [f"o{i}" for i in range(n_orders)],
            "customer_id": [f"c{i}" for i in range(n_orders)],
            "order_status": status,
            "order_purchase_timestamp": purchased,
            "order_approved_at": purchased,
            "order_delivered_carrier_date": purchased,
            "order_delivered_customer_date": pd.Series(delivered).where(status == "delivered"),
            "order_estimated_delivery_date": purchased + pd.Timedelta(days=12),
        }
    )
    customers = pd.DataFrame(
        {
            "customer_id": orders["customer_id"],
            "customer_unique_id": orders["customer_id"],
            "customer_zip_code_prefix": 1000,
            "customer_city": rng.choice(
                ["sao paulo", "rio de janeiro", "belo horizonte"], n_orders
            ),
            "customer_state": rng.choice(STATES, n_orders),
        }
    )
    items = pd.DataFrame(
        {
            "order_id": orders["order_id"],
            "order_item_id": 1,
            "product_id": rng.choice(products["product_id"], n_orders),
            "seller_id": rng.choice(["s1", "s2", "s3"], n_orders),
            "shipping_limit_date": purchased,
            "price": rng.uniform(10, 900, n_orders).round(2),
            "freight_value": rng.uniform(5, 40, n_orders).round(2),
        }
    )
    payments = pd.DataFrame(
        {
            "order_id": orders["order_id"],
            "payment_sequential": 1,
            "payment_type": rng.choice(["credit_card", "boleto", "voucher"], n_orders),
            "payment_installments": rng.integers(1, 6, n_orders),
            "payment_value": items["price"],
        }
    )
    reviews = pd.DataFrame(
        {
            "review_id": [f"r{i}" for i in range(n_orders)],
            "order_id": orders["order_id"],
            "review_score": rng.choice([1, 2, 3, 4, 5], n_orders, p=[0.12, 0.03, 0.08, 0.2, 0.57]),
            "review_comment_title": None,
            "review_comment_message": rng.choice(
                ["", "produto com defeito", "veio errado", "otimo"], n_orders
            ),
            "review_creation_date": delivered,
            "review_answer_timestamp": delivered,
        }
    )
    sellers = pd.DataFrame(
        {
            "seller_id": ["s1", "s2", "s3"],
            "seller_zip_code_prefix": 1000,
            "seller_city": "sao paulo",
            "seller_state": "SP",
        }
    )
    for name, df in {
        "olist_products_dataset.csv": products,
        "product_category_name_translation.csv": translation,
        "olist_orders_dataset.csv": orders,
        "olist_customers_dataset.csv": customers,
        "olist_order_items_dataset.csv": items,
        "olist_order_payments_dataset.csv": payments,
        "olist_order_reviews_dataset.csv": reviews,
        "olist_sellers_dataset.csv": sellers,
    }.items():
        df.to_csv(dest / name, index=False)
    return dest


@pytest.fixture(scope="session")
def fake_olist_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_fake_olist(tmp_path_factory.mktemp("olist"))
