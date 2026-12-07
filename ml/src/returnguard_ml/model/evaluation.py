"""The evaluation report behind the dashboard's "Model selection" page.

`train.py` writes docs/results/model_comparison.md for people reading the repo. This
module writes the same evidence, plus the curves behind it, as JSON
(models/evaluation_report.json) so the dashboard can draw it:

- how each model ranks fraud on the untouched test months (PR curves, PR-AUC with a
  bootstrap interval) and how the race was tuned (every Optuna trial, fold scores,
  which settings mattered);
- why the winner's threshold sits where it does (cost at every threshold) and
  whether its probabilities can be trusted (calibration bins);
- what the winner learned (SHAP importance and how each top feature pushes the score)
  and the logistic regression's weights;
- two small, controlled experiments, run on the same train/valid months with one
  fixed LightGBM, that answer "why no class weights?" and "why drop those two
  features?" with numbers instead of opinions.

Every number comes from this training run. Nothing here is typed in by hand.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_curve

from returnguard_ml.model.dataset import (
    CATEGORICAL_FEATURES,
    DRIFTING_FEATURES,
    MODEL_FEATURES,
    NUMERIC_FEATURES,
    STABLE_FEATURES,
)
from returnguard_ml.model.metrics import decision_cost, probability_metrics, ranking_metrics

if TYPE_CHECKING:
    from returnguard_ml.model.train import TrainConfig, TrainResult

REPORT_VERSION = 1
RECALL_GRID = np.round(np.linspace(0, 1, 51), 2)
THRESHOLD_GRID = np.round(np.arange(0.02, 0.81, 0.02), 2)

# One fixed, modest LightGBM for the controlled experiments: the point is the
# difference between two runs that change one thing, not the best possible score.
EXPERIMENT_PARAMS: dict[str, Any] = {
    "objective": "binary",
    "n_estimators": 300,
    "learning_rate": 0.05,
    "num_leaves": 15,
    "min_child_samples": 30,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.7,
    "deterministic": True,
    "force_col_wise": True,
    "n_jobs": 1,
    "verbose": -1,
}


def _num(v: Any) -> float | None:
    """JSON has no NaN: missing numbers become null."""
    if v is None:
        return None
    f = float(v)
    return f if math.isfinite(f) else None


def _clean(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_clean(v) for v in obj]
    if isinstance(obj, bool | str) or obj is None:
        return obj
    if isinstance(obj, int | np.integer):
        return int(obj)
    if isinstance(obj, float | np.floating):
        return _num(obj)
    return str(obj)


# --------------------------------------------------------------------------------------
# Curves
# --------------------------------------------------------------------------------------


def pr_curve(y: np.ndarray, p: np.ndarray) -> list[dict[str, float | None]]:
    """Best precision reachable at each recall level (interpolated), on a fixed grid."""
    if y.min() == y.max():
        return []
    precision, recall, _ = precision_recall_curve(y, p)
    points = []
    for r in RECALL_GRID:
        reachable = precision[recall >= r]
        points.append({"recall": float(r), "precision": _num(reachable.max())})
    return points


def calibration_bins(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[dict[str, Any]]:
    """Predicted vs actual fraud rate in equal-width probability bins."""
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    out = []
    for b in range(bins):
        m = idx == b
        if m.any():
            out.append(
                {
                    "low": float(edges[b]),
                    "high": float(edges[b + 1]),
                    "count": int(m.sum()),
                    "mean_predicted": float(p[m].mean()),
                    "actual_rate": float(y[m].mean()),
                }
            )
    return out


def threshold_costs(
    y: np.ndarray, p: np.ndarray, refund: np.ndarray, cfg: TrainConfig
) -> list[dict[str, float]]:
    rows = []
    for t in THRESHOLD_GRID:
        c = decision_cost(y, refund, p >= t, cfg.cost)
        rows.append(
            {
                "threshold": float(t),
                "total_cost": c["total_cost"],
                "fraud_refunds_lost": c["fraud_refunds_lost"],
                "review_and_friction": c["review_cost"] + c["friction_cost"],
                "precision": c["precision"],
                "recall": c["recall"],
                "flag_rate": c["flag_rate"],
            }
        )
    return rows


def score_histogram(y: np.ndarray, p: np.ndarray, bins: int = 20) -> list[dict[str, Any]]:
    """How the winner's probabilities spread for fraud vs honest test returns."""
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    yb = y.astype(bool)
    return [
        {
            "low": float(edges[b]),
            "high": float(edges[b + 1]),
            "fraud": int(((idx == b) & yb).sum()),
            "honest": int(((idx == b) & ~yb).sum()),
        }
        for b in range(bins)
    ]


# --------------------------------------------------------------------------------------
# What the models learned
# --------------------------------------------------------------------------------------


def shap_dependence(
    sample: pd.DataFrame, values: np.ndarray, features: list[str], top: int = 6
) -> list[dict[str, Any]]:
    """For the most important features: the average SHAP push per value range.

    This is the "what pattern did the model find" chart: e.g. returns sent back within
    a day of delivery push the score up, returns after two weeks push it down.
    """
    mean_abs = np.abs(values[:, : len(features)]).mean(axis=0)
    order = np.argsort(-mean_abs)[:top]
    out = []
    for i in order:
        name = features[i]
        col, push = sample[name], values[:, i]
        groups: list[dict[str, Any]] = []
        if name in CATEGORICAL_FEATURES:
            labels = col.astype(object).where(col.notna(), "missing").astype(str)
            for label, g in pd.Series(push).groupby(labels.to_numpy()):
                if len(g) >= 5:
                    groups.append({"label": str(label), "count": len(g), "push": float(g.mean())})
            groups.sort(key=lambda g: -g["push"])
            kind = "category"
        else:
            num = pd.to_numeric(col, errors="coerce").astype(float)
            known = num.notna().to_numpy()
            distinct = np.unique(num[known])
            if len(distinct) <= 6:  # flags and small counts: one group per value
                names = {0.0: "no (0)", 1.0: "yes (1)"} if len(distinct) <= 2 else {}
                for value in distinct:
                    m = (num == value).to_numpy()
                    if m.sum() >= 5:
                        groups.append(
                            {
                                "label": names.get(float(value), _range_label(value, value)),
                                "count": int(m.sum()),
                                "push": float(push[m].mean()),
                            }
                        )
                out.append(
                    {
                        "feature": name,
                        "kind": "values",
                        "mean_abs_shap": float(mean_abs[i]),
                        "groups": groups,
                    }
                )
                continue
            try:
                bins = pd.qcut(num[known], q=8, duplicates="drop")
            except ValueError:
                bins = None
            if bins is not None:
                binned = pd.DataFrame(
                    {
                        "value": num[known].to_numpy(),
                        "push": push[known],
                        "bin": bins.cat.codes.to_numpy(),
                    }
                )
                for _, part in binned.groupby("bin", sort=True):
                    groups.append(
                        {
                            "label": _range_label(part["value"].min(), part["value"].max()),
                            "count": len(part),
                            "push": float(part["push"].mean()),
                        }
                    )
            if (~known).sum() >= 5:
                groups.append(
                    {
                        "label": "missing",
                        "count": int((~known).sum()),
                        "push": float(push[~known].mean()),
                    }
                )
            kind = "number"
        out.append(
            {"feature": name, "kind": kind, "mean_abs_shap": float(mean_abs[i]), "groups": groups}
        )
    return out


def _range_label(lo: float, hi: float) -> str:
    def f(v: float) -> str:
        return f"{v:,.0f}" if abs(v) >= 10 or float(v).is_integer() else f"{v:,.2f}"

    return f(lo) if lo == hi else f"{f(lo)} to {f(hi)}"


def logistic_weights(res: TrainResult, top: int = 15) -> list[dict[str, Any]]:
    """The logistic regression's coefficients on standardised inputs.

    Inputs were scaled to mean 0, standard deviation 1, so the weights are comparable:
    +0.8 means one standard deviation more of that feature multiplies the fraud odds by
    e^0.8, about 2.2. One-hot categories compare against the average category.
    """
    from returnguard_ml.model.zoo import LOGISTIC

    scored = res.scored.get(LOGISTIC)
    if scored is None or scored.estimator is None:
        return []
    pipe = scored.estimator.model
    names = [n.split("__", 1)[-1] for n in pipe.named_steps["prep"].get_feature_names_out()]
    coef = np.asarray(pipe.named_steps["lr"].coef_)[0]
    order = np.argsort(-np.abs(coef))[:top]
    return [
        {"feature": names[i], "weight": float(coef[i]), "odds_ratio": float(np.exp(coef[i]))}
        for i in order
    ]


# --------------------------------------------------------------------------------------
# Controlled experiments
# --------------------------------------------------------------------------------------


def _experiment_run(
    train: pd.DataFrame,
    evals: dict[str, pd.DataFrame],
    features: list[str],
    seed: int,
    scale_pos_weight: float = 1.0,
) -> dict[str, float | None]:
    model = lgb.LGBMClassifier(
        **EXPERIMENT_PARAMS, random_state=seed, scale_pos_weight=scale_pos_weight
    )
    model.fit(train[features], train["is_fraud"].to_numpy(dtype=int))
    out: dict[str, float | None] = {}
    for split, df in evals.items():
        y = df["is_fraud"].to_numpy(dtype=int)
        p = np.asarray(model.predict_proba(df[features]))[:, 1]
        ranking = ranking_metrics(y, p)
        probs = probability_metrics(y, p)
        out[f"{split}_pr_auc"] = _num(ranking["pr_auc"])
        out[f"{split}_ece"] = _num(probs["ece"])
        out[f"{split}_mean_predicted"] = _num(probs["mean_predicted"])
        out[f"{split}_actual_rate"] = _num(probs["actual_rate"])
    return out


def class_weight_experiment(res: TrainResult, seed: int) -> dict[str, Any]:
    """Does weighting the rare fraud class up help? Same model, three weights."""
    tr, va = res.split.train, res.split.valid
    pos = float(tr["is_fraud"].sum())
    neg = float(len(tr) - pos)
    balanced = neg / pos if pos else 1.0
    runs = []
    for label, w in (
        ("No weight (1x)", 1.0),
        (f"Square root ({math.sqrt(balanced):.1f}x)", math.sqrt(balanced)),
        (f"Balanced ({balanced:.1f}x)", balanced),
    ):
        runs.append(
            {
                "label": label,
                "weight": w,
                **_experiment_run(tr, {"valid": va}, MODEL_FEATURES, seed, w),
            }
        )
    return {"fraud_share_train": pos / len(tr) if len(tr) else None, "runs": runs}


def drift_experiment(res: TrainResult, seed: int) -> dict[str, Any]:
    """Does adding the two calendar-drifting features help or hurt on later months?"""
    tr, va, te = res.split.train, res.split.valid, res.split.test
    with_drift = [*NUMERIC_FEATURES, *DRIFTING_FEATURES, *CATEGORICAL_FEATURES]
    evals = {"valid": va, "test": te}
    runs = [
        {
            "label": "Stable features only (what the models use)",
            **_experiment_run(tr, evals, list(MODEL_FEATURES), seed),
        },
        {
            "label": "Plus account_age_days and orders_before",
            **_experiment_run(tr, evals, with_drift, seed),
        },
    ]
    medians = [
        {
            "feature": c,
            "drifting": c in DRIFTING_FEATURES,
            "train_median": _num(tr[c].median()),
            "valid_median": _num(va[c].median()),
            "test_median": _num(te[c].median()),
        }
        for c in (*DRIFTING_FEATURES, *STABLE_FEATURES)
    ]
    return {"runs": runs, "medians": medians}


# --------------------------------------------------------------------------------------
# The report
# --------------------------------------------------------------------------------------


def build_report(res: TrainResult, cfg: TrainConfig) -> dict[str, Any]:
    s = res.split
    y_va = s.valid["is_fraud"].to_numpy(dtype=int)
    y_te = s.test["is_fraud"].to_numpy(dtype=int)
    refund_va = s.valid["refund_amount"].to_numpy(dtype=float)
    refund_te = s.test["refund_amount"].to_numpy(dtype=float)
    winner = res.scored[res.winner]

    models = []
    for name, sc in res.scored.items():
        r = res.ranking.loc[name]
        flags = sc.p_test >= sc.threshold
        cost = decision_cost(y_te, refund_te, flags, cfg.cost)
        tuned = res.tuning.get(name)
        models.append(
            {
                "name": name,
                "role": "winner"
                if name == res.winner
                else ("candidate" if name in res.tuning else "reference"),
                "tuning_score": _num(r["tuning_score"]),
                "valid_pr_auc": _num(r["valid_pr_auc"]),
                "test_pr_auc": _num(r["test_pr_auc"]),
                "test_pr_auc_low": _num(r["test_pr_auc_low"]),
                "test_pr_auc_high": _num(r["test_pr_auc_high"]),
                "test_roc_auc": _num(r["test_roc_auc"]),
                "test_recall_at_80_precision": _num(r["test_recall_at_80_precision"]),
                "test_precision_top_5pct": _num(r["test_precision_top_5pct"]),
                "threshold": _num(sc.threshold),
                "test_precision": cost["precision"],
                "test_recall": cost["recall"],
                "test_flag_rate": cost["flag_rate"],
                "test_total_cost": cost["total_cost"],
                "pr_curve": pr_curve(y_te, sc.p_test),
                "params": sc.params,
                "tuning": None
                if tuned is None
                else {
                    "history": tuned.history,
                    "fold_scores": tuned.fold_scores,
                    "param_importance": tuned.param_importance,
                    "n_trees": tuned.n_trees,
                },
            }
        )

    tp = int(((winner.p_test >= winner.threshold) & (y_te == 1)).sum())
    fp = int(((winner.p_test >= winner.threshold) & (y_te == 0)).sum())
    fn = int(((winner.p_test < winner.threshold) & (y_te == 1)).sum())
    tn = int(((winner.p_test < winner.threshold) & (y_te == 0)).sum())

    sample, values = res.shap_sample, res.shap_values
    patterns = (
        shap_dependence(sample, values, list(MODEL_FEATURES))
        if sample is not None and values is not None
        else []
    )

    report = {
        "version": REPORT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "winner": res.winner,
        "seed": cfg.seed,
        "n_trials": cfg.n_trials,
        "cost_model": cfg.cost.as_dict(),
        "split": {
            **asdict(cfg.split),
            "dropped_unlabelled": s.dropped_unlabelled,
            "sizes": [
                {"name": n, "returns": len(df), "fraud_rate": _num(df["is_fraud"].mean())}
                for n, df in (("Train", s.train), ("Valid", s.valid), ("Test", s.test))
            ],
        },
        "models": models,
        "costs": [
            {"policy": str(name), **{k: _num(v) for k, v in row.items()}}
            for name, row in res.costs.iterrows()
        ],
        "threshold": {
            "chosen": winner.threshold,
            "valid": threshold_costs(y_va, winner.p_valid, refund_va, cfg),
            "test": threshold_costs(y_te, winner.p_test, refund_te, cfg),
        },
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "calibration": {
            "before": calibration_bins(y_te, winner.raw_test),
            "after": calibration_bins(y_te, winner.p_test),
            "summary": [
                {"name": str(name), **{k: _num(v) for k, v in row.items()}}
                for name, row in res.calibration.iterrows()
            ],
        },
        "score_histogram": score_histogram(y_te, winner.p_test),
        "importance": [
            {"feature": r["feature"], "mean_abs_shap": float(r["mean_abs_shap"])}
            for _, r in res.importance.head(15).iterrows()
        ],
        "patterns": patterns,
        "pattern_recall": [
            {
                "pattern": str(name),
                "fraud_returns": int(r["fraud returns"]),
                "rules_high_band": _num(r["rules High band"]),
                "model": _num(r["model"]),
            }
            for name, r in res.pattern_recall.iterrows()
        ],
        "logistic_weights": logistic_weights(res),
        "experiments": {
            "params": {
                k: v
                for k, v in EXPERIMENT_PARAMS.items()
                if k not in ("deterministic", "force_col_wise", "n_jobs", "verbose")
            },
            "class_weight": class_weight_experiment(res, cfg.seed),
            "drift": drift_experiment(res, cfg.seed),
        },
        "examples": [
            {
                "return_id": str(r["return_id"]),
                "refund_amount": float(r["refund_amount"]),
                "fraud_probability": float(r["fraud_probability"]),
                "is_fraud": bool(r["is_fraud"]),
                "fraud_pattern": None if pd.isna(r["fraud_pattern"]) else str(r["fraud_pattern"]),
                "reasons": list(r["reasons"]),
            }
            for _, r in res.examples.iterrows()
        ],
    }
    cleaned: dict[str, Any] = _clean(report)
    return cleaned


def write_report_json(report: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=1, allow_nan=False), encoding="utf-8")
