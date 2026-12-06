"""Phase 2: train the ReturnGuard fraud model and compare it with the rule baseline.

    uv run python -m returnguard_ml.model.train            # about 1 to 2 minutes
    uv run mlflow ui --backend-store-uri sqlite:///../mlruns/mlflow.db   # browse runs

Steps:
  1. Build one leak-free row per return and split by time (train / valid / test).
  2. Fit, from simplest to strongest: the rule baseline, logistic regression,
     LightGBM with default settings, LightGBM tuned with Optuna on the valid months.
  3. Calibrate the tuned model's probabilities (Platt scaling, fitted on valid).
  4. Pick the hold threshold that costs the least R$ on valid.
  5. Score the untouched test months once, and write docs/results/model_comparison.md.
  6. Save the model to models/returnguard_lgbm.joblib and log everything to MLflow.
"""

from __future__ import annotations

import argparse
import contextlib
import logging
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import optuna
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from returnguard_ml.evaluate_rules import score_all
from returnguard_ml.model.dataset import (
    CATEGORICAL_FEATURES,
    DRIFTING_FEATURES,
    MODEL_FEATURES,
    NUMERIC_FEATURES,
    STABLE_FEATURES,
    Split,
    SplitConfig,
    build_model_frame,
    load_tables,
    time_folds,
    time_split,
)
from returnguard_ml.model.explain import global_importance, reason_codes
from returnguard_ml.model.metrics import (
    CostModel,
    best_threshold,
    bootstrap_pr_auc_ci,
    decision_cost,
    expected_value_flags,
    probability_metrics,
    ranking_metrics,
)
from returnguard_ml.model.predict import PlattCalibrator, ReturnRiskModel
from returnguard_ml.paths import MLRUNS_DIR, MODELS_DIR, PROCESSED_DIR, RESULTS_DIR

log = logging.getLogger(__name__)

EXPERIMENT = "returnguard-phase2"
FRAUD_PATTERNS = ("wardrobing", "item_swap", "refund_not_returned")


@dataclass(frozen=True)
class TrainConfig:
    seed: int = 42
    n_trials: int = 40
    split: SplitConfig = field(default_factory=SplitConfig)
    cost: CostModel = field(default_factory=CostModel)


# --------------------------------------------------------------------------------------
# Models
# --------------------------------------------------------------------------------------


def _xy(df: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    return df[MODEL_FEATURES], df["is_fraud"].to_numpy(dtype=int)


def fit_logistic(train: pd.DataFrame, seed: int) -> Pipeline:
    """A linear model: the honest 'simple ML' baseline between rules and boosting."""
    cats = list(CATEGORICAL_FEATURES)
    prep = ColumnTransformer(
        [
            (
                "num",
                make_pipeline(SimpleImputer(strategy="median"), StandardScaler()),
                NUMERIC_FEATURES,
            ),
            (
                "cat",
                make_pipeline(
                    SimpleImputer(strategy="most_frequent"), OneHotEncoder(handle_unknown="ignore")
                ),
                cats,
            ),
        ]
    )
    model = Pipeline([("prep", prep), ("lr", LogisticRegression(max_iter=2000, random_state=seed))])
    x, y = _xy(train)
    x = x.assign(**{c: x[c].astype(object) for c in cats})
    model.fit(x, y)
    return model


def predict_logistic(model: Pipeline, df: pd.DataFrame) -> np.ndarray:
    x = df[MODEL_FEATURES]
    x = x.assign(**{c: x[c].astype(object) for c in CATEGORICAL_FEATURES})
    return np.asarray(model.predict_proba(x)[:, 1])


def _base_lgbm_params(seed: int) -> dict[str, Any]:
    return {
        "objective": "binary",
        "random_state": seed,
        "deterministic": True,
        "force_col_wise": True,
        "n_jobs": 1,
        "verbose": -1,
    }


def _proba(model: lgb.LGBMClassifier, df: pd.DataFrame) -> np.ndarray:
    return np.asarray(model.predict_proba(df[MODEL_FEATURES]))[:, 1]


def fit_lgbm(
    train: pd.DataFrame,
    valid: pd.DataFrame | None,
    params: dict[str, Any],
    seed: int,
) -> lgb.LGBMClassifier:
    """Fit LightGBM; with `valid`, stop adding trees once valid PR-AUC stops improving."""
    x, y = _xy(train)
    model = lgb.LGBMClassifier(**{**_base_lgbm_params(seed), **params})
    if valid is None:
        model.fit(x, y)
        return model
    xv, yv = _xy(valid)
    model.fit(
        x,
        y,
        eval_X=(xv,),
        eval_y=(yv,),
        # Log loss is smooth, so it is a steadier stopping signal than PR-AUC.
        eval_metric="binary_logloss",
        callbacks=[lgb.early_stopping(200, first_metric_only=True, verbose=False)],
    )
    return model


def tune_lgbm(
    folds: list[tuple[pd.DataFrame, pd.DataFrame]],
    n_trials: int,
    seed: int,
    on_trial: Any = None,
) -> dict[str, Any]:
    """Search LightGBM settings with Optuna (TPE).

    Objective: mean PR-AUC over expanding time folds. One validation window has only
    about 250 fraud cases, so its PR-AUC moves by a few points by luck alone;
    averaging two windows makes the search chase signal instead of noise.
    """

    def objective(trial: optuna.Trial) -> float:
        params = {
            "n_estimators": 3000,
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.1, log=True),
            "num_leaves": trial.suggest_int("num_leaves", 4, 64, log=True),
            "min_child_samples": trial.suggest_int("min_child_samples", 10, 200, log=True),
            "subsample": trial.suggest_float("subsample", 0.5, 1.0),
            "subsample_freq": 1,
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.3, 1.0),
            "reg_lambda": trial.suggest_float("reg_lambda", 1e-3, 30.0, log=True),
            "min_split_gain": trial.suggest_float("min_split_gain", 0.0, 1.0),
        }
        pr_aucs, iterations = [], []
        for train_df, valid_df in folds:
            model = fit_lgbm(train_df, valid_df, params, seed)
            p = _proba(model, valid_df)
            pr_aucs.append(ranking_metrics(valid_df["is_fraud"].to_numpy(dtype=int), p)["pr_auc"])
            iterations.append(int(model.best_iteration_ or params["n_estimators"]))
        score = float(np.mean(pr_aucs))
        trial.set_user_attr("n_estimators", int(np.mean(iterations)))
        if on_trial is not None:
            on_trial(trial.number, params, score)
        return score

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed))
    study.optimize(objective, n_trials=n_trials)
    best = dict(study.best_params)
    best["n_estimators"] = study.best_trial.user_attrs["n_estimators"]
    best["subsample_freq"] = 1
    return best


# --------------------------------------------------------------------------------------
# Experiment tracking (MLflow). A no-op when tracking is off, e.g. in tests.
# --------------------------------------------------------------------------------------


class Tracker:
    def __init__(self, tracking_dir: Path | None) -> None:
        self.on = tracking_dir is not None
        if tracking_dir is not None:
            import mlflow  # heavy import, so only when tracking is on

            tracking_dir.mkdir(parents=True, exist_ok=True)
            mlflow.set_tracking_uri(f"sqlite:///{(tracking_dir / 'mlflow.db').as_posix()}")
            if mlflow.get_experiment_by_name(EXPERIMENT) is None:
                mlflow.create_experiment(
                    EXPERIMENT, artifact_location=(tracking_dir / "artifacts").as_uri()
                )
            mlflow.set_experiment(EXPERIMENT)
            self.mlflow = mlflow

    @contextlib.contextmanager
    def run(self, name: str) -> Iterator[None]:
        """A run, nested under the active one if there is one."""
        if not self.on:
            yield
            return
        nested = self.mlflow.active_run() is not None
        with self.mlflow.start_run(run_name=name, nested=nested):
            yield

    def log(
        self,
        params: dict[str, Any] | None = None,
        metrics: dict[str, float] | None = None,
        artifacts: list[Path] | None = None,
    ) -> None:
        if not self.on:
            return
        if params:
            self.mlflow.log_params({k: str(v) for k, v in params.items()})
        if metrics:
            self.mlflow.log_metrics({k: v for k, v in metrics.items() if np.isfinite(v)})
        for path in artifacts or []:
            self.mlflow.log_artifact(str(path))


# --------------------------------------------------------------------------------------
# The pipeline
# --------------------------------------------------------------------------------------


@dataclass
class TrainResult:
    model: ReturnRiskModel
    split: Split
    ranking: pd.DataFrame  # rows = model, columns = metric, for valid and test
    calibration: pd.DataFrame
    costs: pd.DataFrame
    pattern_recall: pd.DataFrame
    importance: pd.DataFrame
    examples: pd.DataFrame
    best_params: dict[str, Any]


def _prefixed(prefix: str, d: dict[str, float]) -> dict[str, float]:
    return {f"{prefix}_{k}": v for k, v in d.items()}


def train(frame: pd.DataFrame, cfg: TrainConfig, tracker: Tracker | None = None) -> TrainResult:
    tracker = tracker or Tracker(None)
    split = time_split(frame, cfg.split)
    tr, va, te = split.train, split.valid, split.test
    y_va, y_te = va["is_fraud"].to_numpy(dtype=int), te["is_fraud"].to_numpy(dtype=int)
    log.info("train %d, valid %d, test %d returns", len(tr), len(va), len(te))

    scores: dict[str, tuple[np.ndarray, np.ndarray]] = {}  # name -> (valid, test)

    rules_va = score_all(va)["rule_score"].to_numpy() / 100
    rules_te = score_all(te)["rule_score"].to_numpy() / 100
    scores["Rule baseline"] = (rules_va, rules_te)

    logistic = fit_logistic(tr, cfg.seed)
    scores["Logistic regression"] = (predict_logistic(logistic, va), predict_logistic(logistic, te))

    default = fit_lgbm(tr, None, {}, cfg.seed)
    scores["LightGBM (default)"] = (
        _proba(default, va),
        _proba(default, te),
    )

    with tracker.run("optuna-search"):

        def on_trial(number: int, params: dict[str, Any], pr_auc: float) -> None:
            with tracker.run(f"trial-{number:03d}"):
                tracker.log(params=params, metrics={"mean_fold_pr_auc": pr_auc})

        folds = time_folds(frame, cfg.split.tuning_cuts())
        best_params = tune_lgbm(folds, cfg.n_trials, cfg.seed, on_trial)
        tracker.log(params=best_params)
    tuned = fit_lgbm(tr, None, best_params, cfg.seed)
    raw_va = _proba(tuned, va)
    raw_te = _proba(tuned, te)
    scores["LightGBM (tuned)"] = (raw_va, raw_te)

    calibrator = PlattCalibrator().fit(raw_va, y_va)
    cal_va, cal_te = calibrator.predict(raw_va), calibrator.predict(raw_te)
    scores["LightGBM (tuned + calibrated)"] = (cal_va, cal_te)

    ranking = pd.DataFrame(
        {
            name: {
                **_prefixed("valid", ranking_metrics(y_va, v)),
                **_prefixed("test", ranking_metrics(y_te, t)),
            }
            for name, (v, t) in scores.items()
        }
    ).T
    ci = {name: bootstrap_pr_auc_ci(y_te, t, seed=cfg.seed) for name, (_, t) in scores.items()}
    ranking["test_pr_auc_low"] = [ci[n][0] for n in ranking.index]
    ranking["test_pr_auc_high"] = [ci[n][1] for n in ranking.index]
    for name, (v, t) in scores.items():
        with tracker.run(name):
            tracker.log(
                metrics={
                    **_prefixed("valid", ranking_metrics(y_va, v)),
                    **_prefixed("test", ranking_metrics(y_te, t)),
                }
            )

    calibration = pd.DataFrame(
        {
            "Before calibration": probability_metrics(y_te, raw_te),
            "After calibration": probability_metrics(y_te, cal_te),
        }
    ).T

    # Money: choose the threshold on valid, then apply it unchanged to test.
    threshold, _ = best_threshold(y_va, cal_va, va["refund_amount"].to_numpy(), cfg.cost)
    refund_te = te["refund_amount"].to_numpy(dtype=float)
    policies = {
        "Approve everything (no screening)": np.zeros(len(te), dtype=bool),
        "Rules: hold High band": rules_te * 100 > 70,
        "Rules: hold Medium and High": rules_te * 100 > 40,
        f"Model: hold if p >= {threshold:.2f} (cost-optimal on valid)": cal_te >= threshold,
        "Model: hold if expected loss > cost of holding": expected_value_flags(
            cal_te, refund_te, cfg.cost
        ),
    }
    costs = pd.DataFrame(
        {name: decision_cost(y_te, refund_te, f, cfg.cost) for name, f in policies.items()}
    ).T
    baseline_cost = costs["total_cost"].iloc[0]
    costs["saving_vs_no_screening"] = baseline_cost - costs["total_cost"]

    model_flags = cal_te >= threshold
    pattern_recall = pd.DataFrame(
        {
            pattern: {
                "fraud returns": int((m := (te["fraud_pattern"] == pattern).to_numpy()).sum()),
                "rules High band": float((rules_te[m] * 100 > 70).mean()) if m.any() else 0.0,
                "model": float(model_flags[m].mean()) if m.any() else 0.0,
            }
            for pattern in FRAUD_PATTERNS
        }
    ).T

    contrib = np.asarray(tuned.predict(te[MODEL_FEATURES], pred_contrib=True))
    importance = global_importance(contrib, MODEL_FEATURES)
    top = np.argsort(-cal_te, kind="stable")[:3]
    examples = te.iloc[top][["return_id", "refund_amount", "is_fraud", "fraud_pattern"]].copy()
    examples["fraud_probability"] = cal_te[top]
    examples["reasons"] = reason_codes(te.iloc[top], contrib[top], MODEL_FEATURES)

    model = ReturnRiskModel(
        booster=tuned,
        calibrator=calibrator,
        features=list(MODEL_FEATURES),
        threshold=threshold,
        cost=cfg.cost,
        metadata={
            "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "train_rows": len(tr),
            "split": asdict(cfg.split),
            "params": best_params,
            "test_pr_auc": float(ranking["test_pr_auc"].iloc[-1]),
        },
    )
    return TrainResult(
        model,
        split,
        ranking,
        calibration,
        costs,
        pattern_recall,
        importance,
        examples,
        best_params,
    )


# --------------------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------------------


def _fmt(v: float, kind: str) -> str:
    if not np.isfinite(v):
        return "n/a"
    return {"pct": f"{v:.1%}", "num": f"{v:.3f}", "money": f"{v:,.0f}", "int": f"{v:,.0f}"}[kind]


def report(res: TrainResult, cfg: TrainConfig) -> str:
    s = res.split
    m = res.model
    lines = [
        "# Phase 2 model results",
        "",
        "Generated by `uv run python -m returnguard_ml.model.train` on the seeded simulated",
        f"data. Train: returns before {cfg.split.valid_start}. Valid (tuning, calibration,",
        f"threshold): {cfg.split.valid_start} to {cfg.split.test_start}. Test (scored once):",
        f"from {cfg.split.test_start}, the same months as `rule_baseline.md`.",
        "",
        "| Split | Returns | Fraud rate |",
        "|---|---|---|",
    ]
    for split_name, df in (("Train", s.train), ("Valid", s.valid), ("Test", s.test)):
        lines.append(f"| {split_name} | {len(df):,} | {df['is_fraud'].mean():.1%} |")
    lines += [
        "",
        f"{s.dropped_unlabelled:,} returns were dropped from train/valid because their",
        "inspection (and so their label) finished after the split date.",
        "",
        "## Ranking quality on the test months",
        "",
        "| Model | PR-AUC (95% CI) | ROC-AUC | Recall at 80% precision |"
        " Precision in top 5% | Valid PR-AUC |",
        "|---|---|---|---|---|---|",
    ]
    for name, r in res.ranking.iterrows():
        lines.append(
            f"| {name} | {_fmt(r['test_pr_auc'], 'num')} ({_fmt(r['test_pr_auc_low'], 'num')}"
            f" to {_fmt(r['test_pr_auc_high'], 'num')}) | {_fmt(r['test_roc_auc'], 'num')} | "
            f"{_fmt(r['test_recall_at_80_precision'], 'pct')} | "
            f"{_fmt(r['test_precision_top_5pct'], 'pct')} | {_fmt(r['valid_pr_auc'], 'num')} |"
        )
    lines += [
        "",
        "A random model scores PR-AUC equal to the fraud rate (about 0.11).",
        "Calibration does not change the ranking, only what the probabilities mean.",
        "The interval comes from 300 bootstrap resamples of the test returns.",
        "",
        "## Drift check: why two features are left out of the model",
        "",
        "| Feature | Train median | Test median |",
        "|---|---|---|",
        *(
            f"| `{c}` | {s.train[c].median():,.1f} | {s.test[c].median():,.1f} |"
            for c in (*DRIFTING_FEATURES, *STABLE_FEATURES)
        ),
        "",
        "The first two only grow with calendar time, so a threshold learned on training",
        "months means something different in the test months. The model uses the two",
        "stable rows instead; see `DRIFTING_FEATURES` in `model/dataset.py`.",
        "",
        "## Calibration on the test months",
        "",
        "| | Brier score | Expected calibration error | Mean predicted | Actual fraud rate |",
        "|---|---|---|---|---|",
    ]
    for name, r in res.calibration.iterrows():
        lines.append(
            f"| {name} | {_fmt(r['brier'], 'num')} | {_fmt(r['ece'], 'num')} | "
            f"{_fmt(r['mean_predicted'], 'pct')} | {_fmt(r['actual_rate'], 'pct')} |"
        )
    c = m.cost
    lines += [
        "",
        "## Money on the test months (R$)",
        "",
        f"Assumed costs: a missed fraud loses its refund, every hold costs R$ {c.review_cost:.0f}"
        f" of analyst time, and holding an honest return costs another "
        f"R$ {c.honest_friction_cost:.0f} in customer goodwill.",
        "",
        "| Policy | Held | Precision | Recall | Fraud refunds lost | Review + friction |"
        " Total cost | Saving vs no screening |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, r in res.costs.iterrows():
        lines.append(
            f"| {name} | {_fmt(r['flagged'], 'int')} ({_fmt(r['flag_rate'], 'pct')}) | "
            f"{_fmt(r['precision'], 'pct')} | {_fmt(r['recall'], 'pct')} | "
            f"{_fmt(r['fraud_refunds_lost'], 'money')} | "
            f"{_fmt(r['review_cost'] + r['friction_cost'], 'money')} | "
            f"{_fmt(r['total_cost'], 'money')} | {_fmt(r['saving_vs_no_screening'], 'money')} |"
        )
    lines += [
        "",
        "## Share of each fraud pattern caught (test months)",
        "",
        "| Pattern | Fraud returns | Rules: High band | Model at chosen threshold |",
        "|---|---|---|---|",
    ]
    for name, r in res.pattern_recall.iterrows():
        lines.append(
            f"| {name} | {int(r['fraud returns'])} | {_fmt(r['rules High band'], 'pct')} | "
            f"{_fmt(r['model'], 'pct')} |"
        )
    lines += [
        "",
        "## What drives the model (mean absolute SHAP value, test months)",
        "",
        "| Rank | Feature | Mean abs SHAP (log-odds) |",
        "|---|---|---|",
    ]
    for i, r in res.importance.head(12).iterrows():
        lines.append(f"| {int(str(i)) + 1} | `{r['feature']}` | {r['mean_abs_shap']:.3f} |")
    lines += [
        "",
        "## Reason codes for the three riskiest test returns",
        "",
    ]
    for _, r in res.examples.iterrows():
        truth = f"fraud ({r['fraud_pattern']})" if r["is_fraud"] else "labelled honest"
        lines.append(
            f"- **{r['return_id']}**, refund R$ {r['refund_amount']:,.2f}, "
            f"p = {r['fraud_probability']:.2f}, actually {truth}: " + "; ".join(r["reasons"])
        )
    lines += [
        "",
        "## Tuned LightGBM settings",
        "",
        "```",
        *(f"{k} = {v}" for k, v in sorted(res.best_params.items())),
        "```",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--trials", type=int, default=TrainConfig.n_trials)
    parser.add_argument("--out", type=Path, default=RESULTS_DIR / "model_comparison.md")
    parser.add_argument("--model", type=Path, default=MODELS_DIR / "returnguard_lgbm.joblib")
    parser.add_argument("--no-mlflow", action="store_true", help="skip experiment tracking")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    cfg = TrainConfig(n_trials=args.trials)
    tracker = Tracker(None if args.no_mlflow else MLRUNS_DIR)
    frame = build_model_frame(load_tables(args.data))
    with tracker.run("phase2-train"):
        tracker.log(
            params={
                "seed": cfg.seed,
                "n_trials": cfg.n_trials,
                **asdict(cfg.split),
                **cfg.cost.as_dict(),
            }
        )
        res = train(frame, cfg, tracker)
        text = report(res, cfg)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        res.model.save(args.model)
        tracker.log(
            params={"threshold": res.model.threshold},
            metrics={str(k): float(v) for k, v in res.ranking.iloc[-1].items()},
            artifacts=[args.out, args.model],
        )
    print(text)
    print(f"Model saved to {args.model}")


if __name__ == "__main__":
    main()
