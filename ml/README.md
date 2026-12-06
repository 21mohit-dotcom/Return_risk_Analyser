# ReturnGuard ML

Everything data and model related: downloading Olist, simulating customers,
returns and fraud, leak-free features, the rule baseline, and (Phase 2) model
training. It is its own `uv` project so the API image never installs pandas.

## Phase 1 in four commands

```bash
cd ml
uv sync                                          # install dependencies
uv run python -m returnguard_ml.data.download    # Olist CSVs -> data/raw/olist (about 125 MB)
uv run python -m returnguard_ml.data.simulate    # -> data/processed/*.csv (seeded, about 10 s)
uv run python -m returnguard_ml.evaluate_rules   # -> docs/results/rule_baseline.md
```

Then load it into Postgres (needs `docker compose up db`):

```bash
cd ../backend
uv run alembic upgrade head
uv run python -m app.db.seed
```

## Phase 2: train the model

```bash
uv run python -m returnguard_ml.model.train      # 15 to 20 minutes; needs the Phase 1 CSVs
uv run mlflow ui --backend-store-uri sqlite:///../mlruns/mlflow.db   # browse runs
```

It writes `docs/results/model_comparison.md` and saves the model to
`models/returnguard_model.joblib` (not committed; rebuild it with the command).
Add `--trials 10` for a quicker search (about 5 minutes) or `--no-mlflow` to skip tracking.

Open `notebooks/01_eda.ipynb` to see the data explored with charts
(`uv run jupyter` is not installed; open it in VS Code or view it on GitHub).

## What is real and what is simulated

| Data | Source |
|---|---|
| Orders, timestamps, status, delivery dates, late flag | **Real** (Olist) |
| Products, categories, prices, freight, sellers | **Real** (Olist) |
| Payment type and installments, 1 to 5 star review | **Real** (Olist) |
| Customers (name, city, signup date) and which customer placed each order | Simulated |
| Returns: reason, text, days to return, refund, inspection result | Simulated, grounded in the real review and delivery |
| Fraud labels (`is_fraud`, `fraud_pattern`) and customer personas | Simulated ground truth |

Why: only about 3% of Olist customers ever bought twice, and Olist has no
returns or fraud labels (no public dataset does). See
[`docs/learning/phase-1-data.md`](../docs/learning/phase-1-data.md).

## Layout

```
src/returnguard_ml/
  data/download.py     fetch the Olist CSVs (no Kaggle login)
  data/simulate.py     customers, order re-assignment, returns, fraud, label noise
  features.py          history features computed only from data before each return
  scoring/rules.py     RuleScorer: the baseline and future API fallback
  evaluate_rules.py    PR-AUC, recall at 80% precision, refunds held, per band
  model/dataset.py     one leak-free row per return, drift-safe features, time split
  model/metrics.py     PR-AUC, calibration error, R$ cost of decisions, best threshold
  model/zoo.py         candidates: Random Forest, LightGBM, XGBoost, CatBoost (one interface)
  model/train.py       fair race with Optuna, pick the winner, calibration, MLflow, report
  model/explain.py     SHAP reason codes in plain words
  model/predict.py     ReturnRiskModel: the saved model the Phase 3 API will load
notebooks/01_eda.ipynb exploration with charts
tests/                 runs on a tiny fake Olist, no download needed
```

Checks: `uv run ruff check . && uv run ruff format --check . && uv run mypy src tests && uv run pytest --cov`
