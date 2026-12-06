"""Batch-score existing returns, then refresh the customer summary table.

    uv run python -m app.jobs.score_returns                     # returns since 2018-06-01
    uv run python -m app.jobs.score_returns --since 2018-01-01 --replace

Why: the database is loaded with historical returns that were never scored, so
the dashboard would start empty. This job scores them as if each had just been
requested (each one only sees history from before its own request time), saves
the scores, and opens review cases for the high-risk ones.

The default start date is the model's TEST period, so the review queue shows
returns the model never saw in training. Phase 6 turns this into a nightly job.
"""

from __future__ import annotations

import argparse
import logging
import time
from datetime import datetime

import pandas as pd
from returnguard_ml.model.dataset import build_model_frame
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.ml.features import feature_snapshot, history_tables
from app.ml.history import load_history
from app.ml.scorer import ReturnScorer
from app.models import ReviewCase, RiskScore
from app.services.customer_features import refresh_customer_features
from app.services.rules import active_rules
from app.services.scoring import utc_now

log = logging.getLogger("app.jobs.score_returns")

DEFAULT_SINCE = "2018-06-01"  # start of the model's test period (see ml/README.md)
BATCH = 2_000


def _clear_batch_scores(db: Session) -> None:
    """Delete earlier batch scores and their open cases.
    Scores whose case an analyst already decided are kept: that is real work."""
    decided = select(ReviewCase.risk_score_id).where(ReviewCase.status == "decided")
    old = select(RiskScore.id).where(RiskScore.source == "batch", RiskScore.id.not_in(decided))
    db.execute(delete(ReviewCase).where(ReviewCase.risk_score_id.in_(old)))
    db.execute(delete(RiskScore).where(RiskScore.source == "batch", RiskScore.id.not_in(decided)))


def score_since(
    db: Session, scorer: ReturnScorer, since: datetime, replace: bool
) -> dict[str, int]:
    already = select(RiskScore.return_id).where(RiskScore.source == "batch")
    if replace:
        _clear_batch_scores(db)
    done = set(db.scalars(already))

    started = time.perf_counter()
    frame = build_model_frame(history_tables(load_history(db.connection(), None)))
    frame = frame[(frame["requested_at"] >= pd.Timestamp(since)) & ~frame["return_id"].isin(done)]
    frame = frame.reset_index(drop=True)
    log.info("features built", extra={"rows": len(frame), "seconds": time.perf_counter() - started})

    counts = {"scored": 0, "high": 0, "rules_fallback": 0}
    now = utc_now()
    for start in range(0, len(frame), BATCH):
        chunk = frame.iloc[start : start + BATCH]
        results = scorer.score_frame(chunk, lambda: active_rules(db))
        rows = [
            {
                "return_id": int(row["return_id"]),
                "customer_id": int(row["customer_id"]),
                "score": res.score,
                "fraud_probability": res.fraud_probability,
                "band": res.band,
                "action": res.action,
                "scorer": res.scorer,
                "model_version": res.model_version,
                "top_reasons": res.reasons,
                "features": feature_snapshot(row),
                "source": "batch",
                "scored_at": now,
            }
            for (_, row), res in zip(chunk.iterrows(), results, strict=True)
        ]
        ids = db.scalars(
            insert(RiskScore).returning(RiskScore.id, sort_by_parameter_order=True), rows
        )
        cases = [
            {"risk_score_id": sid, "return_id": r["return_id"], "status": "open"}
            for sid, r in zip(ids.all(), rows, strict=True)
            if r["band"] == "high"
        ]
        if cases:
            db.execute(insert(ReviewCase), cases)
        counts["scored"] += len(rows)
        counts["high"] += len(cases)
        counts["rules_fallback"] += sum(r["scorer"] == "rules" for r in rows)
    refresh_customer_features(db.connection())
    db.commit()
    return counts


def main() -> None:
    configure_logging(settings.log_level)
    parser = argparse.ArgumentParser(description="Score stored returns in bulk.")
    parser.add_argument("--since", default=DEFAULT_SINCE, help="first request date (YYYY-MM-DD)")
    parser.add_argument("--replace", action="store_true", help="re-score earlier batch scores")
    args = parser.parse_args()

    scorer = ReturnScorer.from_path(settings.model_path, settings.medium_band_ratio)
    with SessionLocal() as db:
        counts = score_since(db, scorer, datetime.fromisoformat(args.since), args.replace)
    print(
        f"scored {counts['scored']:,} returns with {scorer.version}: "
        f"{counts['high']:,} held for review, {counts['rules_fallback']:,} by the rule fallback"
    )


if __name__ == "__main__":
    main()
