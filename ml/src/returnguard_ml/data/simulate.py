"""Build the ReturnGuard dataset: real Olist orders + simulated customers, returns and fraud.

Why simulate on top of real data?
    Olist gives us real orders, products, prices, sellers, delivery times and
    customer reviews. It has two gaps for a return-fraud project:
      1. Only about 3% of Olist customers ever ordered twice, so "this customer's
         past returns" would be empty for almost everyone.
      2. There is no return or refund column, and no public dataset has fraud labels.
    So we keep every real order and re-assign it to a simulated customer base where
    people buy repeatedly, then simulate returns whose probability is grounded in
    the real review score, review text and late delivery of each order.

Run (after `python -m returnguard_ml.data.download`):

    uv run python -m returnguard_ml.data.simulate

Outputs in data/processed/: customers, products, sellers, orders, order_items, returns.
Everything is seeded, so the same seed always gives the same files.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker

from returnguard_ml.paths import PROCESSED_DIR, RAW_OLIST_DIR

# --------------------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------------------

HONEST = "honest"
SERIAL_RETURNER = "serial_returner"  # returns a lot, but honestly: the "hard negative"
WARDROBING = "wardrobing"  # uses the item once, returns it within 1 to 3 days
ITEM_SWAP = "item_swap"  # sends back a different, cheaper or broken item
REFUND_NOT_RETURNED = "refund_not_returned"  # claims a refund, item never reaches the warehouse
ABUSER_PERSONAS = (WARDROBING, ITEM_SWAP, REFUND_NOT_RETURNED)

REASONS = ("size_issue", "defective", "not_as_described", "changed_mind", "wrong_item")
INSPECTION_RESULTS = ("ok", "damaged", "used", "mismatch", "not_received")


@dataclass(frozen=True)
class SimConfig:
    seed: int = 42
    n_customers: int = 20_000
    # Olist's busy period. Before 2017 and after Aug 2018 there are only a handful of orders.
    start: str = "2017-01-01"
    end: str = "2018-09-01"  # exclusive
    persona_shares: dict[str, float] = field(
        default_factory=lambda: {
            HONEST: 0.90,
            SERIAL_RETURNER: 0.05,
            WARDROBING: 0.02,
            ITEM_SWAP: 0.015,
            REFUND_NOT_RETURNED: 0.015,
        }
    )
    # Share of fraud returns recorded as legit (fraud nobody caught), and of legit
    # returns recorded as fraud (wrong accusations). Keeps the labels realistic.
    missed_fraud_rate: float = 0.10
    false_accusation_rate: float = 0.01


# Olist category (English) -> one of five groups we reason about.
CATEGORY_GROUP_KEYWORDS: dict[str, tuple[str, ...]] = {
    "fashion": ("fashio", "watches", "luggage", "bags"),
    "electronics": (
        "computers",
        "electronics",
        "telephony",
        "tablets",
        "consoles",
        "audio",
        "pc_gamer",
        "cine_photo",
        "appliances",
    ),
    "beauty": ("health_beauty", "perfumery", "diapers"),
    "home": (
        "bed_bath",
        "furniture",
        "housewares",
        "home",
        "garden",
        "kitchen",
        "construction",
        "air_conditioning",
        "la_cuisine",
    ),
}
CATEGORY_GROUPS = ("fashion", "electronics", "beauty", "home", "other")

# Share of delivered items an honest customer returns, per group (before review signals).
BASE_RETURN_RATE = {
    "fashion": 0.12,
    "electronics": 0.05,
    "beauty": 0.02,
    "home": 0.04,
    "other": 0.03,
}

# How much more often each persona returns than an honest customer.
PERSONA_RETURN_MULTIPLIER = {
    HONEST: 1.0,
    SERIAL_RETURNER: 6.0,
    WARDROBING: 1.0,
    ITEM_SWAP: 1.0,
    REFUND_NOT_RETURNED: 1.0,
}
# Abusers: chance they try their scheme on an item, by group. Fixed rates, because
# their returns are driven by the scheme, not by whether the product was good.
ABUSE_RATE = {
    WARDROBING: {"fashion": 0.25, "electronics": 0.12, "beauty": 0.04, "home": 0.03, "other": 0.03},
    ITEM_SWAP: {"fashion": 0.05, "electronics": 0.20, "beauty": 0.03, "home": 0.05, "other": 0.05},
    REFUND_NOT_RETURNED: {
        "fashion": 0.10,
        "electronics": 0.12,
        "beauty": 0.06,
        "home": 0.06,
        "other": 0.06,
    },
}
# Which order categories each persona is drawn to (a multiplier on assignment weight).
CATEGORY_AFFINITY = {
    HONEST: {},
    SERIAL_RETURNER: {"fashion": 2.0},
    WARDROBING: {"fashion": 4.0, "electronics": 2.0},
    ITEM_SWAP: {"electronics": 4.0},
    REFUND_NOT_RETURNED: {"electronics": 2.0, "fashion": 1.5},
}
# Abusers and serial returners shop more often than average.
PERSONA_ACTIVITY = {
    HONEST: 1.0,
    SERIAL_RETURNER: 2.0,
    WARDROBING: 2.0,
    ITEM_SWAP: 1.5,
    REFUND_NOT_RETURNED: 1.5,
}

# Real-data grounding: how a review score changes the honest return probability.
REVIEW_SCORE_MULTIPLIER = {1: 4.0, 2: 2.5, 3: 1.3, 4: 0.8, 5: 0.5}
LATE_DELIVERY_MULTIPLIER = 1.5
COMPLAINT_KEYWORD_MULTIPLIER = 3.0

# Portuguese review keywords (accents stripped) -> the return reason they point to.
REVIEW_KEYWORD_REASONS: tuple[tuple[str, str], ...] = (
    ("defeito", "defective"),
    ("quebrad", "defective"),
    ("errad", "wrong_item"),
    ("diferente", "not_as_described"),
    ("devol", "changed_mind"),
    ("troca", "size_issue"),
    ("reembols", "changed_mind"),
)

HONEST_REASON_MIX = {
    "fashion": {"size_issue": 0.45, "not_as_described": 0.20, "changed_mind": 0.20,
                "defective": 0.10, "wrong_item": 0.05},
    "electronics": {"defective": 0.50, "not_as_described": 0.20, "changed_mind": 0.20,
                    "wrong_item": 0.10, "size_issue": 0.0},
    "default": {"defective": 0.30, "not_as_described": 0.30, "changed_mind": 0.30,
                "wrong_item": 0.10, "size_issue": 0.0},
}  # fmt: skip

# Free-text reasons. Abusers write short, vague ones more often.
REASON_TEXTS = {
    "size_issue": ["Size is too small", "Too big, need a smaller size", "Does not fit well"],
    "defective": [
        "Stopped working after two days",
        "Screen has dead pixels",
        "Arrived broken",
        "Battery does not charge",
    ],
    "not_as_described": [
        "Colour is different from the photos",
        "Material feels cheap, not as described",
        "Missing features listed on the page",
    ],
    "changed_mind": ["Found it cheaper elsewhere", "Bought by mistake", "No longer needed"],
    "wrong_item": ["Received a different model", "Wrong colour sent", "Wrong item in the box"],
}
VAGUE_TEXTS = ["not good", "dont want", "not ok", "bad", "return it", "no reason", ""]


# --------------------------------------------------------------------------------------
# Loading Olist
# --------------------------------------------------------------------------------------


def category_group(category: object) -> str:
    if not isinstance(category, str):
        return "other"
    for group, keywords in CATEGORY_GROUP_KEYWORDS.items():
        if any(k in category for k in keywords):
            return group
    return "other"


def strip_accents(text: pd.Series) -> pd.Series:
    return (
        text.fillna("")
        .str.lower()
        .str.normalize("NFKD")
        .str.encode("ascii", errors="ignore")
        .str.decode("ascii")
    )


@dataclass
class OlistData:
    orders: pd.DataFrame
    items: pd.DataFrame
    products: pd.DataFrame
    sellers: pd.DataFrame
    customers: pd.DataFrame


def load_olist(raw_dir: Path, cfg: SimConfig) -> OlistData:
    def read(name: str) -> pd.DataFrame:
        return pd.read_csv(raw_dir / name)

    orders = read("olist_orders_dataset.csv")
    for col in [
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ]:
        orders[col] = pd.to_datetime(orders[col])
    in_window = orders["order_purchase_timestamp"].between(
        pd.Timestamp(cfg.start), pd.Timestamp(cfg.end), inclusive="left"
    )
    orders = orders[in_window].copy()

    products = read("olist_products_dataset.csv")
    translation = read("product_category_name_translation.csv")
    products = products.merge(translation, on="product_category_name", how="left")
    products["category"] = products["product_category_name_english"].fillna("unknown")
    products["category_group"] = products["category"].map(category_group)

    items = read("olist_order_items_dataset.csv")
    items = items[items["order_id"].isin(orders["order_id"])].copy()

    payments = read("olist_order_payments_dataset.csv")
    # One row per order: the payment type that paid the most, plus installments.
    main_payment = (
        payments.sort_values("payment_value", ascending=False)
        .drop_duplicates("order_id")
        .set_index("order_id")[["payment_type", "payment_installments"]]
    )
    orders = orders.join(main_payment, on="order_id")

    reviews = pd.read_csv(
        raw_dir / "olist_order_reviews_dataset.csv",
        dtype={"review_comment_title": str, "review_comment_message": str},
    )
    reviews["review_creation_date"] = pd.to_datetime(reviews["review_creation_date"])
    # A few orders have several reviews: keep the latest.
    reviews = reviews.sort_values("review_creation_date").drop_duplicates("order_id", keep="last")
    reviews["review_text"] = strip_accents(
        reviews["review_comment_title"].fillna("")
        + " "
        + reviews["review_comment_message"].fillna("")
    )
    orders = orders.merge(
        reviews[["order_id", "review_score", "review_text"]], on="order_id", how="left"
    )
    orders["review_text"] = orders["review_text"].fillna("")

    customers = read("olist_customers_dataset.csv")
    orders = orders.merge(
        customers[["customer_id", "customer_city", "customer_state"]], on="customer_id"
    )
    sellers = read("olist_sellers_dataset.csv")
    return OlistData(orders, items, products, sellers, customers)


# --------------------------------------------------------------------------------------
# Simulation steps
# --------------------------------------------------------------------------------------


def make_customers(
    olist_orders: pd.DataFrame, cfg: SimConfig, rng: np.random.Generator
) -> pd.DataFrame:
    """Create the simulated customer base, spread across states like Olist's orders."""
    state_share = olist_orders["customer_state"].value_counts(normalize=True)
    states = rng.choice(
        state_share.index.to_numpy(), size=cfg.n_customers, p=state_share.to_numpy()
    )

    personas = list(cfg.persona_shares)
    persona = rng.choice(personas, size=cfg.n_customers, p=list(cfg.persona_shares.values()))

    # Shopping frequency is very uneven in real shops: a long tail of heavy buyers.
    # Capped so no single simulated customer owns hundreds of orders.
    activity = np.clip(rng.lognormal(mean=0.0, sigma=0.9, size=cfg.n_customers), 0.1, 6.0)
    activity *= np.array([PERSONA_ACTIVITY[p] for p in persona])

    # A real city from that state, picked in proportion to how many orders it had.
    cities = np.empty(cfg.n_customers, dtype=object)
    by_state = olist_orders.groupby("customer_state")["customer_city"]
    for state, city_series in by_state:
        mask = states == state
        if mask.any():
            cities[mask] = rng.choice(city_series.to_numpy(), size=int(mask.sum()))

    fake = Faker("pt_BR")
    fake.seed_instance(cfg.seed)
    names = [fake.name() for _ in range(cfg.n_customers)]

    ids = [f"C{i:06d}" for i in range(1, cfg.n_customers + 1)]
    return pd.DataFrame(
        {
            "customer_id": ids,
            "name": names,
            "email": [f"{cid.lower()}@example.com" for cid in ids],
            "city": cities,
            "state": states,
            "persona": persona,  # hidden ground truth: never a model feature
            "activity": activity,
        }
    )


def assign_orders(
    orders: pd.DataFrame,
    order_group: pd.Series,
    customers: pd.DataFrame,
    rng: np.random.Generator,
) -> pd.Series:
    """Give every real order to a simulated customer in the same state.

    Each customer's chance of getting an order = activity x affinity for that order's
    category group, so wardrobers end up with many fashion orders, and so on.
    """
    owner = pd.Series(index=orders.index, dtype=object)
    groups = order_group.reindex(orders.index).fillna("other")
    keys = orders["customer_state"].astype(str) + "|" + groups.astype(str)
    for key, idx in orders.groupby(keys).groups.items():
        state, group = str(key).split("|")
        pool = customers[customers["state"] == state]
        if pool.empty:  # tiny state with no simulated customer: use anyone
            pool = customers
        affinity = np.array([CATEGORY_AFFINITY[p].get(str(group), 1.0) for p in pool["persona"]])
        weights = pool["activity"].to_numpy() * affinity
        owner.loc[idx] = rng.choice(
            pool["customer_id"].to_numpy(), size=len(idx), p=weights / weights.sum()
        )
    return owner


def pick_weighted(options: dict[str, float], rng: np.random.Generator) -> str:
    keys = list(options)
    probs = np.array(list(options.values()), dtype=float)
    return str(rng.choice(keys, p=probs / probs.sum()))


def simulate_returns(items: pd.DataFrame, cfg: SimConfig, rng: np.random.Generator) -> pd.DataFrame:
    """Decide which delivered items come back, why, and whether it was fraud.

    `items` has one row per order item with order, customer and product columns.
    """
    delivered = items[
        (items["order_status"] == "delivered") & items["order_delivered_customer_date"].notna()
    ]
    rows: list[dict[str, object]] = []
    for it in delivered.itertuples(index=False):
        persona = str(it.persona)
        group = str(it.category_group)
        review_text = str(it.review_text)
        keyword_reason = next((r for k, r in REVIEW_KEYWORD_REASONS if k in review_text), None)

        # 1) Honest-style return probability, grounded in the order's real review and delivery.
        p_honest = BASE_RETURN_RATE[group] * PERSONA_RETURN_MULTIPLIER.get(persona, 1.0)
        score = float(it.review_score)  # type: ignore[arg-type]
        if not np.isnan(score):
            p_honest *= REVIEW_SCORE_MULTIPLIER[int(score)]
        if bool(it.is_late):
            p_honest *= LATE_DELIVERY_MULTIPLIER
        if keyword_reason is not None:
            p_honest *= COMPLAINT_KEYWORD_MULTIPLIER
        p_honest = min(p_honest, 0.9)

        # 2) Abusers may also run their scheme on this item.
        p_abuse = ABUSE_RATE[persona][group] if persona in ABUSER_PERSONAS else 0.0

        u = rng.random()
        if u < p_abuse:
            pattern = persona
        elif u < p_abuse + (1 - p_abuse) * p_honest:
            pattern = "none"
        else:
            continue  # kept the item

        rows.append(_build_return(it, pattern, group, keyword_reason, rng))

    returns = pd.DataFrame(rows)
    if returns.empty:
        return returns

    # Label noise: some fraud is never caught, and some honest customers are wrongly flagged.
    true_fraud = returns["fraud_pattern"] != "none"
    flip = np.where(
        true_fraud,
        rng.random(len(returns)) < cfg.missed_fraud_rate,
        rng.random(len(returns)) < cfg.false_accusation_rate,
    )
    returns["is_fraud"] = (true_fraud ^ flip).astype(int)
    returns = returns.sort_values("requested_at").reset_index(drop=True)
    returns.insert(0, "return_id", [f"R{i:07d}" for i in range(1, len(returns) + 1)])
    return returns


def _build_return(
    it: object,
    pattern: str,
    group: str,
    keyword_reason: str | None,
    rng: np.random.Generator,
) -> dict[str, object]:
    delivered_at: pd.Timestamp = it.order_delivered_customer_date  # type: ignore[attr-defined]
    price = float(it.price)  # type: ignore[attr-defined]
    freight = float(it.freight_value)  # type: ignore[attr-defined]

    if pattern == WARDROBING:
        reason = pick_weighted({"size_issue": 0.6, "changed_mind": 0.4}, rng)
        days = int(rng.integers(1, 4))
        inspection = "used" if rng.random() < 0.6 else "ok"
        vague_p = 0.5
    elif pattern == ITEM_SWAP:
        reason = pick_weighted({"defective": 0.6, "not_as_described": 0.4}, rng)
        days = int(rng.integers(3, 16))
        inspection = "mismatch" if rng.random() < 0.7 else "damaged"
        vague_p = 0.3
    elif pattern == REFUND_NOT_RETURNED:
        reason = pick_weighted({"wrong_item": 0.5, "defective": 0.3, "not_as_described": 0.2}, rng)
        days = int(rng.integers(2, 12))
        inspection = "not_received" if rng.random() < 0.75 else "ok"
        vague_p = 0.4
    else:  # honest return
        if keyword_reason is not None and rng.random() < 0.7:
            reason = keyword_reason
        else:
            mix = HONEST_REASON_MIX.get(group, HONEST_REASON_MIX["default"])
            reason = pick_weighted(mix, rng)
        days = int(min(30, 1 + rng.gamma(shape=2.0, scale=4.0)))
        r = rng.random()
        if reason == "defective":
            inspection = "damaged" if r < 0.6 else "ok"
        else:
            # Honest returns sometimes look bad too: worn by mistake, lost by the carrier.
            inspection = (
                "used"
                if r < 0.04
                else "mismatch"
                if r < 0.05
                else "not_received"
                if r < 0.06
                else "ok"
            )
        vague_p = 0.08

    text = (
        str(rng.choice(VAGUE_TEXTS))
        if rng.random() < vague_p
        else str(rng.choice(REASON_TEXTS[reason]))
    )
    requested_at = delivered_at + pd.Timedelta(days=days, hours=int(rng.integers(0, 24)))
    return {
        "order_id": it.order_id,  # type: ignore[attr-defined]
        "order_item_id": it.order_item_id,  # type: ignore[attr-defined]
        "customer_id": it.sim_customer_id,  # type: ignore[attr-defined]
        "product_id": it.product_id,  # type: ignore[attr-defined]
        "category_group": group,
        "requested_at": requested_at,
        "days_to_return": days,
        "reason": reason,
        "reason_text": text,
        "refund_amount": round(price + freight, 2),
        # Known only after the parcel reaches the warehouse (about a week later),
        # so it must never be used to score *this* return. Past results are fair game.
        "inspection_result": inspection,
        "inspected_at": requested_at + pd.Timedelta(days=7),
        "fraud_pattern": pattern,  # hidden ground truth
    }


# --------------------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------------------


@dataclass
class SimulatedData:
    customers: pd.DataFrame
    products: pd.DataFrame
    sellers: pd.DataFrame
    orders: pd.DataFrame
    order_items: pd.DataFrame
    returns: pd.DataFrame

    def tables(self) -> dict[str, pd.DataFrame]:
        return {
            "customers": self.customers,
            "products": self.products,
            "sellers": self.sellers,
            "orders": self.orders,
            "order_items": self.order_items,
            "returns": self.returns,
        }


def simulate(olist: OlistData, cfg: SimConfig = SimConfig()) -> SimulatedData:
    rng = np.random.default_rng(cfg.seed)
    orders = olist.orders.copy()
    products = olist.products[
        ["product_id", "category", "category_group", "product_weight_g", "product_photos_qty"]
    ]

    # Each order's "main" group = group of its most expensive item.
    item_groups = olist.items.merge(products, on="product_id", how="left")
    item_groups["category_group"] = item_groups["category_group"].fillna("other")
    order_group = (
        item_groups.sort_values("price", ascending=False)
        .drop_duplicates("order_id")
        .set_index("order_id")["category_group"]
    )

    customers = make_customers(orders, cfg, rng)
    orders = orders.set_index("order_id", drop=False)
    orders["sim_customer_id"] = assign_orders(orders, order_group, customers, rng)
    orders = orders.reset_index(drop=True)
    orders["is_late"] = (
        orders["order_delivered_customer_date"] > orders["order_estimated_delivery_date"]
    )

    # Account signup: before the first order. Abusers often use fresh accounts.
    first_order = orders.groupby("sim_customer_id")["order_purchase_timestamp"].min()
    customers = customers[customers["customer_id"].isin(first_order.index)].copy()
    customers["first_order_at"] = customers["customer_id"].map(first_order)
    abuser = customers["persona"].isin(ABUSER_PERSONAS).to_numpy()
    lead_days = np.where(
        abuser, rng.exponential(20, len(customers)), rng.exponential(250, len(customers))
    )
    customers["signup_date"] = (
        customers["first_order_at"] - pd.to_timedelta(lead_days.round() + 1, unit="D")
    ).dt.normalize()
    pay = orders.groupby("sim_customer_id")["payment_type"].agg(
        lambda s: s.mode().iat[0] if not s.mode().empty else "credit_card"
    )
    customers["payment_pref"] = customers["customer_id"].map(pay)
    customers = customers.drop(columns=["activity", "first_order_at"])

    items = olist.items.merge(products, on="product_id", how="left")
    items["category_group"] = items["category_group"].fillna("other")
    items["category"] = items["category"].fillna("unknown")
    items = items.merge(
        orders[
            [
                "order_id",
                "sim_customer_id",
                "order_status",
                "order_purchase_timestamp",
                "order_delivered_customer_date",
                "is_late",
                "review_score",
                "review_text",
            ]
        ],
        on="order_id",
    )
    items = items.merge(customers[["customer_id", "persona"]], left_on="sim_customer_id",
                        right_on="customer_id").drop(columns="customer_id")  # fmt: skip
    returns = simulate_returns(items, cfg, rng)

    out_orders = orders.rename(
        columns={
            "sim_customer_id": "customer_id_sim",
            "customer_id": "olist_customer_id",
            "order_purchase_timestamp": "purchased_at",
            "order_delivered_customer_date": "delivered_at",
            "order_estimated_delivery_date": "estimated_delivery_at",
            "order_status": "status",
        }
    )
    out_orders = out_orders.rename(columns={"customer_id_sim": "customer_id"})[
        [
            "order_id",
            "customer_id",
            "olist_customer_id",
            "purchased_at",
            "delivered_at",
            "estimated_delivery_at",
            "status",
            "is_late",
            "payment_type",
            "payment_installments",
            "review_score",
        ]
    ]
    out_items = olist.items[
        ["order_id", "order_item_id", "product_id", "seller_id", "price", "freight_value"]
    ]
    return SimulatedData(
        customers=customers.reset_index(drop=True),
        products=products,
        sellers=olist.sellers,
        orders=out_orders,
        order_items=out_items,
        returns=returns,
    )


def save(data: SimulatedData, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in data.tables().items():
        df.to_csv(out_dir / f"{name}.csv", index=False)


def summary(data: SimulatedData) -> str:
    orders_per_customer = data.orders.groupby("customer_id").size()
    r = data.returns
    persona_share = data.customers["persona"].value_counts(normalize=True)
    delivered_items = data.order_items.merge(
        data.orders[data.orders["status"] == "delivered"][["order_id"]], on="order_id"
    )
    lines = [
        f"customers        {len(data.customers):,}",
        f"orders           {len(data.orders):,}",
        f"order items      {len(data.order_items):,}",
        f"repeat customers {(orders_per_customer > 1).mean():.1%} "
        f"(median {orders_per_customer.median():.0f} orders, max {orders_per_customer.max()})",
        f"returns          {len(r):,} ({len(r) / len(delivered_items):.1%} of delivered items)",
        f"fraud returns    {int(r['is_fraud'].sum()):,} ({r['is_fraud'].mean():.1%} of returns)",
        "personas         " + ", ".join(f"{k} {v:.1%}" for k, v in persona_share.items()),
        "fraud patterns   "
        + ", ".join(f"{k} {v:,}" for k, v in r["fraud_pattern"].value_counts().items()),
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate ReturnGuard data on top of Olist.")
    parser.add_argument("--raw", type=Path, default=RAW_OLIST_DIR)
    parser.add_argument("--out", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--seed", type=int, default=SimConfig.seed)
    parser.add_argument("--customers", type=int, default=SimConfig.n_customers)
    args = parser.parse_args()

    cfg = SimConfig(seed=args.seed, n_customers=args.customers)
    data = simulate(load_olist(args.raw, cfg), cfg)
    save(data, args.out)
    print(summary(data))
    print(f"Saved to {args.out}")


if __name__ == "__main__":
    main()
