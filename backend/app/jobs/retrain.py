"""Retrain the production model with analyst verdicts, promote it only if not worse.

    uv run python -m app.jobs.retrain              # retrain, compare, promote if not worse
    uv run python -m app.jobs.retrain --dry-run    # compare only, never promote
    uv run python -m app.jobs.retrain --force      # run even with few new verdicts

With Docker:  docker compose run --rm retrain

Steps:
  1. Read every return from Postgres and build features with the training code.
  2. Attach labels: the analyst verdict where there is one, else the inspection label.
  3. Fit a challenger (champion's family and settings) on the training rows,
     calibrate it, and score both models on the holdout (see app/ml/retrain.py).
  4. Promote: archive the current model file, then swap the challenger in. The API
     notices the new file and loads it on its next request.
  5. Record the run in models/retraining/runs.json for the dashboard.
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from returnguard_ml.model.dataset import build_model_frame
from returnguard_ml.model.predict import ReturnRiskModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.ml.features import history_tables
from app.ml.history import load_history
from app.ml.retrain import RetrainConfig, RetrainOutcome, retrain
from app.ml.scorer import file_version
from app.models import ReviewCase, SimReturnLabel
from app.schemas.retraining import GateCheck, HoldoutMetrics, RetrainRun, RunModel, SplitRows
from app.services.retraining import append_run, labels_through, load_runs, retraining_dir

log = logging.getLogger("app.jobs.retrain")


class NotEnoughLabelsError(Exception):
    pass


def _labels(db: Session) -> tuple[pd.DataFrame, pd.DataFrame]:
    inspection = pd.DataFrame(
        db.execute(select(SimReturnLabel.return_id, SimReturnLabel.is_fraud)).all(),
        columns=["return_id", "is_fraud"],
    )
    analyst = pd.DataFrame(
        db.execute(
            select(
                ReviewCase.return_id,
                ReviewCase.decision == "fraud",
                ReviewCase.decided_at,
            ).where(ReviewCase.status == "decided")
        ).all(),
        columns=["return_id", "is_fraud", "decided_at"],
    )
    return inspection, analyst


def _metrics(m: dict[str, float]) -> HoldoutMetrics:
    def num(v: float) -> float | None:
        return None if pd.isna(v) else round(float(v), 6)

    return HoldoutMetrics(
        pr_auc=num(m["pr_auc"]),
        roc_auc=num(m["roc_auc"]),
        recall_at_80_precision=num(m["recall_at_80_precision"]),
        precision=m["precision"],
        recall=m["recall"],
        hold_rate=m["hold_rate"],
        total_cost=m["total_cost"],
        fraud_refunds_lost=m["fraud_refunds_lost"],
        threshold=m["threshold"],
        fraud_caught=int(m["fraud_caught"]),
        fraud_missed=int(m["fraud_missed"]),
        false_alarms=int(m["false_alarms"]),
        held=int(m["held"]),
        fraud_refunds_saved=m["fraud_refunds_saved"],
        review_cost=m["review_cost"],
        friction_cost=m["friction_cost"],
    )


def _run_model(model: ReturnRiskModel, version: str, metrics: dict[str, float]) -> RunModel:
    return RunModel(
        version=version,
        family=str(model.metadata.get("model_family", "model")),
        trained_at=model.metadata.get("trained_at"),
        metrics=_metrics(metrics),
    )


def run(
    db: Session,
    model_path: Path,
    cfg: RetrainConfig,
    *,
    dry_run: bool = False,
    force: bool = False,
) -> RetrainRun:
    started = datetime.now(UTC).replace(tzinfo=None)
    champion = ReturnRiskModel.load(model_path)
    champion_version = file_version(model_path, champion.metadata)
    folder = retraining_dir(model_path)
    history_file = folder / "runs.json"
    runs = load_runs(history_file)

    inspection, analyst = _labels(db)
    previous = labels_through(runs)
    new = int((analyst["decided_at"] > previous).sum()) if previous else len(analyst)
    if new < cfg.min_new_labels and not force:
        raise NotEnoughLabelsError(
            f"{new} new analyst verdicts since the last run; {cfg.min_new_labels} needed "
            "(use --force to run anyway)."
        )

    frame = build_model_frame(history_tables(load_history(db.connection(), None)))
    db.rollback()  # end the read-only transaction before the long training step
    log.info("features built", extra={"rows": len(frame), "analyst_labels": len(analyst)})
    outcome: RetrainOutcome = retrain(champion, frame, inspection, analyst, cfg)

    # Save the challenger next to the live file, so promotion is one atomic rename.
    folder.mkdir(parents=True, exist_ok=True)
    candidate = folder / "candidate.joblib"
    outcome.challenger.metadata["retrained_from"] = champion_version
    outcome.challenger.save(candidate)
    challenger_version = file_version(candidate, outcome.challenger.metadata)

    promote = outcome.promoted and not dry_run
    if promote:
        archive = folder / "archive"
        archive.mkdir(exist_ok=True)
        shutil.copy2(model_path, archive / f"{champion_version}.joblib")
        os.replace(candidate, model_path)
    else:
        candidate.unlink()

    record = RetrainRun(
        id=(runs[-1].id + 1) if runs else 1,
        started_at=started,
        finished_at=datetime.now(UTC).replace(tzinfo=None),
        outcome="dry_run" if dry_run else ("promoted" if promote else "kept"),
        checks=[GateCheck(**asdict(c)) for c in outcome.checks],
        champion=_run_model(champion, champion_version, outcome.champion_metrics),
        challenger=_run_model(outcome.challenger, challenger_version, outcome.challenger_metrics),
        holdout_from=outcome.holdout_from.date(),
        data_end=outcome.data_end.date(),
        rows={k: SplitRows(**v) for k, v in outcome.rows.items()},
        analyst_labels=len(analyst),
        new_analyst_labels=new,
        label_conflicts=outcome.label_conflicts,
        labels_through=analyst["decided_at"].max() if len(analyst) else previous,
    )
    if not dry_run:
        append_run(history_file, record)
    return record


def main() -> None:
    configure_logging(settings.log_level)
    defaults = RetrainConfig()
    parser = argparse.ArgumentParser(description="Retrain the model with analyst verdicts.")
    parser.add_argument("--dry-run", action="store_true", help="compare only, do not promote")
    parser.add_argument("--force", action="store_true", help="run even with few new verdicts")
    parser.add_argument("--min-new-labels", type=int, default=defaults.min_new_labels)
    args = parser.parse_args()
    cfg = RetrainConfig(min_new_labels=args.min_new_labels)
    if not settings.model_path.exists():
        sys.exit(f"No production model at {settings.model_path}. Run the setup first.")
    with SessionLocal() as db:
        try:
            r = run(db, settings.model_path, cfg, dry_run=args.dry_run, force=args.force)
        except NotEnoughLabelsError as exc:
            sys.exit(str(exc))

    print(f"Run {r.id}: {r.outcome.upper()}")
    print(f"  champion   {r.champion.version}")
    print(f"  challenger {r.challenger.version}")
    tr = r.rows["train"]
    print(f"  training rows {tr.rows:,} ({tr.analyst:,} analyst verdicts)")
    print(f"  holdout {r.rows['holdout'].rows:,} returns from {r.holdout_from} to {r.data_end}")
    for c in r.checks:
        print(f"  {'PASS' if c.passed else 'FAIL'} {c.detail}")
    if r.outcome == "promoted":
        print("The API loads the new model on its next request.")
    log.info("retrain finished", extra={"run": r.id, "outcome": r.outcome, **asdict(cfg)})


if __name__ == "__main__":
    main()
