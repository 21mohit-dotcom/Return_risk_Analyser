"""The feedback loop's records: analyst labels (live from Postgres) and the history
of retraining runs (models/retraining/runs.json, written by app.jobs.retrain).

The run history lives next to the model files on purpose: it describes those
files (which one is live, which one it replaced), and it survives a database
reload. The archive folder keeps every replaced model, so a promotion can be
rolled back by copying a file.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.retrain import RetrainConfig
from app.ml.scorer import ReturnScorer
from app.models import ReviewCase, SimReturnLabel
from app.schemas.retraining import (
    FeedbackLabels,
    LabelWeek,
    LiveModel,
    RetrainingOverview,
    RetrainPolicy,
    RetrainRun,
)
from app.services.scoring import utc_now


def retraining_dir(model_path: Path | None = None) -> Path:
    return (model_path or settings.model_path).parent / "retraining"


def runs_path(model_path: Path | None = None) -> Path:
    return retraining_dir(model_path) / "runs.json"


_lock = threading.Lock()
_cache: dict[Path, tuple[float, list[RetrainRun]]] = {}


def load_runs(path: Path) -> list[RetrainRun]:
    """Every recorded run, oldest first. Re-read only when the file changes."""
    try:
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        return []
    with _lock:
        hit = _cache.get(path)
        if hit is not None and hit[0] == mtime:
            return hit[1]
        raw: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
        runs = [RetrainRun.model_validate(r) for r in raw]
        _cache[path] = (mtime, runs)
        return runs


def append_run(path: Path, run: RetrainRun) -> None:
    """Add a run to the history. Written to a temporary file first, then swapped in,
    so a reader never sees half a file."""
    runs = load_runs(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    data = [r.model_dump(mode="json") for r in [*runs, run]]
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def labels_through(runs: list[RetrainRun]) -> datetime | None:
    seen = [r.labels_through for r in runs if r.labels_through is not None]
    return max(seen) if seen else None


def feedback_labels(db: Session, since: datetime | None) -> FeedbackLabels:
    decided = ReviewCase.status == "decided"
    total, fraud, new = db.execute(
        select(
            func.count(),
            func.count().filter(ReviewCase.decision == "fraud"),
            func.count().filter(ReviewCase.decided_at > since) if since else func.count(),
        ).where(decided)
    ).one()
    disagree = db.scalar(
        select(func.count())
        .select_from(ReviewCase)
        .join(SimReturnLabel, SimReturnLabel.return_id == ReviewCase.return_id)
        .where(decided, (ReviewCase.decision == "fraud") != SimReturnLabel.is_fraud)
    )
    week = func.date_trunc("week", ReviewCase.decided_at).label("week")
    rows = db.execute(
        select(
            week,
            func.count().filter(ReviewCase.decision == "fraud"),
            func.count().filter(ReviewCase.decision == "legit"),
        )
        .where(decided, ReviewCase.decided_at >= utc_now() - timedelta(weeks=12))
        .group_by(week)
        .order_by(week)
    ).all()
    return FeedbackLabels(
        total=total,
        fraud=fraud,
        legit=total - fraud,
        since_last_run=new,
        disagree_with_inspection=disagree or 0,
        by_week=[LabelWeek(week=w.date(), fraud=f, legit=lg) for w, f, lg in rows],
    )


def live_model(scorer: ReturnScorer) -> LiveModel:
    if scorer.model is None:
        return LiveModel(
            version=scorer.version, family=None, threshold=None, trained_at=None, source="rules"
        )
    meta = scorer.model.metadata
    return LiveModel(
        version=scorer.version,
        family=scorer.family,
        threshold=scorer.threshold,
        trained_at=meta.get("trained_at"),
        source="retraining" if meta.get("source") == "retraining" else "training",
    )


def policy(cfg: RetrainConfig | None = None) -> RetrainPolicy:
    cfg = cfg or RetrainConfig()
    return RetrainPolicy(
        holdout_share=cfg.holdout_share,
        calibration_share=cfg.calibration_share,
        min_new_labels=cfg.min_new_labels,
        max_pr_auc_drop=cfg.max_pr_auc_drop,
    )


def overview(db: Session, scorer: ReturnScorer) -> RetrainingOverview:
    runs = load_runs(runs_path())
    return RetrainingOverview(
        live=live_model(scorer),
        labels=feedback_labels(db, labels_through(runs)),
        policy=policy(),
        runs=list(reversed(runs)),
    )
