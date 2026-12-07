#!/bin/sh
# Everything `make data`, `make train` and `make demo` do, in one go, inside Docker.
# data/ and models/ are mounted from your computer, so the results stay after the
# container exits, and steps that are already done are skipped on the next run.
set -eu
TRIALS="${TRIALS:-10}"

echo "== 1/5 Download the Olist data (about 125 MB, skipped if already there)"
(cd ml && uv run --no-sync python -m returnguard_ml.data.download)

echo "== 2/5 Simulate customers, returns and fraud"
if [ -f data/processed/returns.csv ]; then
    echo "data/processed already exists, skipping"
else
    (cd ml && uv run --no-sync python -m returnguard_ml.data.simulate)
fi

echo "== 3/5 Train the model (${TRIALS} Optuna trials per model; about 5 minutes for 10)"
# models/compare/ holds every trained model for the dashboard's model comparison and
# models/evaluation_report.json feeds the model selection page (both added after
# Phase 4); models saved before those existed are trained again once.
if [ -f models/returnguard_model.joblib ] && [ -d models/compare ] \
    && [ -f models/evaluation_report.json ] && [ "${RETRAIN:-0}" != "1" ]; then
    echo "models/ already has the trained models, skipping (set RETRAIN=1 to redo)"
else
    (cd ml && uv run --no-sync python -m returnguard_ml.model.train \
        --trials "$TRIALS" --no-mlflow --out ../models/model_comparison.md \
        --compare-dir ../models/compare --report-json ../models/evaluation_report.json)
fi

echo "== 4/5 Create tables and load the data into Postgres"
cd backend
uv run --no-sync alembic upgrade head
uv run --no-sync python -m app.db.seed

echo "== 5/5 Demo logins, then score the test months to fill the review queue"
uv run --no-sync python -m app.jobs.create_user --demo
uv run --no-sync python -m app.jobs.score_returns

echo
echo "Done. Now run:  docker compose restart api"
echo "Then open http://localhost:8000/docs and log in as analyst@returnguard.dev / analyst-demo-pass"
