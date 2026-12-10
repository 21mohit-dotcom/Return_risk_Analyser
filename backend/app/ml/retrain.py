"""Retraining from reviewer feedback: champion vs challenger.

Every analyst verdict on a held return is a label the model did not have when it
was trained. This module turns those verdicts into training rows, trains a new
model (the *challenger*) with the production model's own family and settings,
and compares it with the production model (the *champion*) on the same recent
returns that neither of them was trained on. The challenger replaces the
champion only if it is not worse.

Labels, best source first:
  1. analyst   the reviewer's decision on a held return (fraud or legit)
  2. inspection the outcome confirmed after the item came back to the warehouse
               (in this project: the simulated ground truth in sim_return_labels)

How the labelled returns are split (by customer, so one customer's recent returns
are never split between training and holdout, and by a fixed hash, so every run
uses the same holdout):

  recent returns      requested on or after the champion's last training data
                      (`holdout_from`). The champion never saw any of them.
    holdout           half of the recent customers. Both models are scored here,
                      each at its own threshold. Never used for training, by any run.
    rest              the other half: training rows for the challenger. This is
                      where most analyst verdicts land.
  older returns       training rows, as before.
  calibration         a fixed 20% of the non-holdout customers: Platt scaling and
                      the cost-optimal hold threshold, as in training.

Hyperparameters are NOT searched again: a scheduled retrain refits the proven
settings on fresher labels (seconds), while a full model search is a separate,
rarer job (`returnguard_ml.model.train`, ~15 minutes).
"""

from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd
from returnguard_ml.model.metrics import (
    best_threshold,
    decision_cost,
    ranking_metrics,
)
from returnguard_ml.model.predict import PlattCalibrator, ReturnRiskModel


@dataclass(frozen=True)
class RetrainConfig:
    # Returns from this date on were never seen by the original model. Read from the
    # model's metadata when it has it (the start of its test period).
    holdout_from: str = "2018-06-01"
    holdout_share: float = 0.5
    calibration_share: float = 0.2
    # A retrain is only worth it once enough new verdicts have come in.
    min_new_labels: int = 20
    # Promotion gate: the challenger may lose at most this much holdout PR-AUC,
    # and must not cost more R$ on the holdout.
    max_pr_auc_drop: float = 0.005
    seed: int = 42


@dataclass
class RetrainOutcome:
    promoted: bool
    checks: list[GateCheck]
    challenger: ReturnRiskModel
    holdout_from: pd.Timestamp
    data_end: pd.Timestamp
    rows: dict[str, dict[str, int]]  # split -> {rows, fraud, analyst}
    champion_metrics: dict[str, float]
    challenger_metrics: dict[str, float]
    label_conflicts: int  # analyst verdicts that disagree with the inspection label
    extra: dict[str, Any] = field(default_factory=dict)


def attach_labels(
    frame: pd.DataFrame, inspection: pd.DataFrame, analyst: pd.DataFrame
) -> pd.DataFrame:
    """Give each return its best known label and where it came from.

    `inspection`: return_id, is_fraud (known once the return has been inspected).
    `analyst`: return_id, is_fraud, decided_at. An analyst verdict wins over the
    inspection label: it is the decision the business actually acted on, and the
    only label a brand-new return can have. Returns without any label are dropped.
    """
    out = frame.drop(columns=["is_fraud"], errors="ignore").copy()
    insp = inspection.set_index("return_id")["is_fraud"].astype(bool)
    has_insp = out["return_id"].isin(insp.index) & out["inspected_at"].notna()
    out["label_inspection"] = out["return_id"].map(insp).where(has_insp)

    verdict = analyst.set_index("return_id")
    out["label_analyst"] = out["return_id"].map(verdict["is_fraud"].astype(bool))
    out["decided_at"] = pd.to_datetime(out["return_id"].map(verdict["decided_at"]))

    is_analyst = out["label_analyst"].notna()
    out["label_source"] = np.where(
        is_analyst, "analyst", np.where(out["label_inspection"].notna(), "inspection", "")
    )
    label = out["label_analyst"].where(is_analyst, out["label_inspection"])
    out = out[out["label_source"] != ""].copy()
    out["is_fraud"] = label.loc[out.index].astype(bool).astype(int)
    return out.reset_index(drop=True)


def label_conflicts(labelled: pd.DataFrame) -> int:
    both = labelled["label_analyst"].notna() & labelled["label_inspection"].notna()
    a = labelled.loc[both, "label_analyst"].astype(bool)
    b = labelled.loc[both, "label_inspection"].astype(bool)
    return int((a != b).sum())


def customer_hash(customer_id: pd.Series, salt: int) -> np.ndarray:
    """A fixed number in [0, 1) per customer: the same customer always gets the same
    value, so the holdout never changes between runs. A real hash (BLAKE2), not
    Python's hash(), which changes every time Python starts, and not CRC32, which
    gives similar ids similar values."""
    return np.array(
        [
            int.from_bytes(hashlib.blake2b(f"{salt}:{cid}".encode(), digest_size=8).digest())
            / 2**64
            for cid in customer_id
        ],
        dtype=float,
    )


def split(
    labelled: pd.DataFrame, cfg: RetrainConfig, holdout_from: pd.Timestamp
) -> dict[str, pd.DataFrame]:
    recent = (labelled["requested_at"] >= holdout_from).to_numpy()
    holdout = recent & (customer_hash(labelled["customer_id"], cfg.seed) < cfg.holdout_share)
    cal = ~holdout & (customer_hash(labelled["customer_id"], cfg.seed + 1) < cfg.calibration_share)
    train = ~holdout & ~cal
    return {
        "train": labelled[train].reset_index(drop=True),
        "calibration": labelled[cal].reset_index(drop=True),
        "holdout": labelled[holdout].reset_index(drop=True),
    }


def evaluate(model: ReturnRiskModel, holdout: pd.DataFrame) -> dict[str, float]:
    """Ranking quality and money for one model on the holdout, at its own threshold."""
    y = holdout["is_fraud"].to_numpy(dtype=int)
    p = model.predict_proba(holdout)
    refund = holdout["refund_amount"].to_numpy(dtype=float)
    money = decision_cost(y, refund, p >= model.threshold, model.cost)
    ranks = ranking_metrics(y, p)
    return {
        "pr_auc": ranks["pr_auc"],
        "roc_auc": ranks["roc_auc"],
        "recall_at_80_precision": ranks["recall_at_80_precision"],
        "precision": money["precision"],
        "recall": money["recall"],
        "hold_rate": money["flag_rate"],
        "total_cost": money["total_cost"],
        "fraud_refunds_lost": money["fraud_refunds_lost"],
        "threshold": model.threshold,
        # Plain counts and money parts, so the dashboard can say "caught 4 more frauds".
        "fraud_caught": float((y.astype(bool) & (p >= model.threshold)).sum()),
        "fraud_missed": float((y.astype(bool) & (p < model.threshold)).sum()),
        "false_alarms": float((~y.astype(bool) & (p >= model.threshold)).sum()),
        "held": money["flagged"],
        "fraud_refunds_saved": money["fraud_refunds_saved"],
        "review_cost": money["review_cost"],
        "friction_cost": money["friction_cost"],
    }


def fit_challenger(
    champion: ReturnRiskModel, train: pd.DataFrame, cal: pd.DataFrame, seed: int
) -> ReturnRiskModel:
    """Same family and settings as the champion, refit on the new labels."""
    estimator = type(champion.estimator)(seed)
    params = dict(champion.metadata.get("params") or {})
    estimator.fit(train, None, params)
    y_cal = cal["is_fraud"].to_numpy(dtype=int)
    raw = estimator.predict(cal)
    calibrator = PlattCalibrator().fit(raw, y_cal)
    threshold, _ = best_threshold(
        y_cal,
        calibrator.predict(raw),
        cal["refund_amount"].to_numpy(dtype=float),
        champion.cost,
    )
    metadata = copy.deepcopy(champion.metadata)
    metadata.update(
        {
            "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "train_rows": len(train),
            "params": params,
            "source": "retraining",
        }
    )
    return ReturnRiskModel(
        estimator=estimator,
        calibrator=calibrator,
        features=list(champion.features),
        threshold=threshold,
        cost=champion.cost,
        metadata=metadata,
    )


@dataclass(frozen=True)
class GateCheck:
    name: str
    passed: bool
    detail: str


def promotion_decision(
    champion: dict[str, float], challenger: dict[str, float], cfg: RetrainConfig
) -> tuple[bool, list[GateCheck]]:
    """Promote only if the challenger is not worse on the holdout. Every check is
    reported, passed or not, so the decision can be audited later."""
    drop = champion["pr_auc"] - challenger["pr_auc"]
    checks = [
        GateCheck(
            "pr_auc",
            bool(np.isfinite(challenger["pr_auc"])) and drop <= cfg.max_pr_auc_drop,
            f"Holdout PR-AUC {challenger['pr_auc']:.3f} vs {champion['pr_auc']:.3f}, "
            f"allowed drop {cfg.max_pr_auc_drop:.3f}",
        ),
        GateCheck(
            "cost",
            challenger["total_cost"] <= champion["total_cost"],
            f"Holdout cost R$ {challenger['total_cost']:,.0f} vs "
            f"R$ {champion['total_cost']:,.0f}, must not be higher",
        ),
    ]
    return all(c.passed for c in checks), checks


def _counts(df: pd.DataFrame) -> dict[str, int]:
    return {
        "rows": len(df),
        "fraud": int(df["is_fraud"].sum()),
        "analyst": int((df["label_source"] == "analyst").sum()),
    }


def holdout_start(champion: ReturnRiskModel, cfg: RetrainConfig) -> pd.Timestamp:
    """Where the champion's knowledge ends: its own test period, or the config default."""
    meta = champion.metadata
    value = meta.get("holdout_from") or (meta.get("split") or {}).get("test_start")
    return pd.Timestamp(value or cfg.holdout_from)


def retrain(
    champion: ReturnRiskModel,
    frame: pd.DataFrame,
    inspection: pd.DataFrame,
    analyst: pd.DataFrame,
    cfg: RetrainConfig = RetrainConfig(),
) -> RetrainOutcome:
    labelled = attach_labels(frame, inspection, analyst)
    start = holdout_start(champion, cfg)
    parts = split(labelled, cfg, start)
    for name, part in parts.items():
        if part["is_fraud"].nunique() < 2:
            raise ValueError(
                f"The {name} split has {len(part)} labelled returns and only one class;"
                " wait for more data."
            )
    challenger = fit_challenger(champion, parts["train"], parts["calibration"], cfg.seed)
    # Every later run must keep the same holdout, whatever this model's metadata says.
    challenger.metadata["holdout_from"] = start.date().isoformat()
    champ_m = evaluate(champion, parts["holdout"])
    chal_m = evaluate(challenger, parts["holdout"])
    promoted, checks = promotion_decision(champ_m, chal_m, cfg)
    return RetrainOutcome(
        promoted=promoted,
        checks=checks,
        challenger=challenger,
        holdout_from=start,
        data_end=pd.Timestamp(labelled["requested_at"].max()),
        rows={name: _counts(part) for name, part in parts.items()},
        champion_metrics=champ_m,
        challenger_metrics=chal_m,
        label_conflicts=label_conflicts(labelled),
    )
