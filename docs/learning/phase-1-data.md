# Phase 1 learning guide: data and the rule baseline

This guide explains what Phase 1 built, why it is built this way, and how to
talk about it in an interview. Read it with the code open next to it.

---

## 1. The big picture

```
Olist CSVs (real)          ml/ (simulate)                     backend/ (Postgres)
data/raw/olist  ──────►  data/processed/*.csv  ──── seed ──►  customers, orders, order_items,
  orders, items,           + simulated customers                products, sellers, returns
  products, reviews        + simulated returns                  + sim_return_labels
                           + fraud labels                       + sim_customer_personas
                                   │
                                   ▼
                     features.py ─► RuleScorer ─► docs/results/rule_baseline.md
```

## 2. Why "real data + simulation" (the hybrid)

We checked the Olist data before building anything (`/mnt/project-files/data-review/`):

- **Good:** 99,441 clean orders over 20 steady months, real prices, real delivery
  dates, and 99% of orders have a real 1 to 5 star review.
- **Gap 1:** only 3.1% of customers ever ordered twice. A return-fraud model lives
  on customer history ("returned 6 of the last 8 orders"), so this had to be fixed.
- **Gap 2:** no return column, and no public dataset has fraud labels.

So the simulator keeps every real order and only changes **who** placed it, then
adds returns and fraud. Interview line: *"I used real transactions for realism
and simulated only what no public dataset has, grounding it in real signals."*

## 3. How the simulator works (`ml/src/returnguard_ml/data/simulate.py`)

1. **Customers.** 20,000 simulated shoppers spread across Brazilian states like the
   real orders. Each gets a hidden persona: honest (90%), serial returner (5%,
   returns a lot but honestly), or an abuser (5%): wardrobing, item swap or
   refund-not-returned.
2. **Re-assign orders.** Each real order goes to a customer *in the same state*.
   Heavier shoppers get more orders, and abusers are drawn to the categories they
   abuse (wardrobers to fashion, item swappers to electronics).
3. **Returns.** For every delivered item, an honest return is more likely when the
   real review was bad (1 star = 4x), the delivery was late (1.5x), or the review
   text mentions a defect or wrong item (3x). Abusers also run their scheme.
4. **Fraud traces.** Wardrobers return in 1 to 3 days, swappers' parcels fail
   inspection as a "mismatch", and refund-not-returned parcels never arrive.
5. **Label noise.** 10% of fraud is recorded as legit (never caught) and 1% of
   honest returns are wrongly marked fraud. Real labels are messy; a perfect score
   would be a red flag.

Everything uses one seeded random generator, so the same seed gives identical files.

Result: about 9,500 returns, 11% of them fraud. That is close to what US retailers
report (NRF and Appriss: about $101B of $743B returned in 2023 was fraud).

## 4. Data leakage (the favourite interview question)

When scoring a return requested at time T, `features.py` only uses:

- orders bought before T,
- returns requested before T,
- inspection results that came back before T (never this return's own result).

`tests/test_features.py::test_no_leakage_of_pending_inspection` proves the last
one: a failed inspection only counts once it has actually happened.

## 5. The rule baseline (`scoring/rules.py`)

Ten readable rules add points (high return ratio, past failed inspection, return
within 2 days, vague reason, new account, refund over R$ 500, and so on). The
total, capped at 100, maps to the bands in the README: Low, Medium or High.

It is plain Python with no pandas, because Phase 3's API will use it as the
fallback when the model cannot load, and the admin page will edit its weights.

Its results (`docs/results/rule_baseline.md`) are deliberately modest. The
High band is precise but catches few fraud cases. That gap is what the Phase 2
model has to close, and the comparison table is the strongest thing to show.

## 6. The database

`returns` holds only what a real shop knows. Ground truth lives in separate
`sim_return_labels` and `sim_customer_personas` tables, so nobody accidentally
uses a label as a feature. Two composite indexes, `orders(customer_id,
purchased_at)` and `returns(customer_id, requested_at)`, serve the most common
query: "this customer's history before time T".

## 7. Commands

```bash
make data        # download Olist, simulate, score the rule baseline
make seed        # load into Postgres (start it first: docker compose up -d db)
make test-ml     # lint, types, tests for ml/
```
