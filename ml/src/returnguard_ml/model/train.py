"""Phase 2: train the ReturnGuard fraud model and choose it fairly among several.

    uv run python -m returnguard_ml.model.train    # 15 to 20 minutes; --trials 10 for ~5
    uv run mlflow ui --backend-store-uri sqlite:///../mlruns/mlflow.db   # browse runs

Steps:
  1. Build one leak-free row per return and split by time (train / valid / test).
  2. Reference points: the rule baseline and logistic regression.
  3. Candidates: Random Forest, LightGBM, XGBoost and CatBoost. Each gets the same
     Optuna budget on the same expanding time folds.
  4. Per candidate: refit on train, calibrate on valid (Platt scaling), pick the hold
     threshold that costs the least R$ on valid.
  5. The winner is the candidate with the best tuning score. Test data plays no
     part in that choice: picking by test score would make the test score optimistic.
  6. Score the untouched test months once and write docs/results/model_comparison.md.
  7. Save the winner to models/returnguard_model.joblib and log everything to MLflow.
"""

from __future__ import annotations

import argparse
import contextlib
import logging
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import optuna
import pandas as pd

from returnguard_ml.evaluate_rules import score_all
from returnguard_ml.model.dataset import (
    DRIFTING_FEATURES,
    MODEL_FEATURES,
    STABLE_FEATURES,
    Split,
    SplitConfig,
    build_model_frame,
    load_tables,
    time_folds,
    time_split,
)
from returnguard_ml.model.evaluation import build_report, write_report_json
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
from returnguard_ml.model.zoo import (
    CANDIDATES,
    LOGISTIC,
    Candidate,
    LogisticReference,
    fit_logistic,
    predict_logistic,
)
from returnguard_ml.paths import MLRUNS_DIR, MODELS_DIR, PROCESSED_DIR, RESULTS_DIR

log = logging.getLogger(__name__)

EXPERIMENT = "returnguard-phase2"
FRAUD_PATTERNS = ("wardrobing", "item_swap", "refund_not_returned")
RULES = "Rule baseline"
Folds = list[tuple[pd.DataFrame, pd.DataFrame]]


@dataclass(frozen=True)
class TrainConfig:
    seed: int = 42
    n_trials: int = 40
    split: SplitConfig = field(default_factory=SplitConfig)
    cost: CostModel = field(default_factory=CostModel)
    candidates: tuple[type[Candidate], ...] = CANDIDATES


# --------------------------------------------------------------------------------------
# Reference model: logistic regression
# --------------------------------------------------------------------------------------


# Lives in zoo.py so saved files point at an importable class (not __main__).


# --------------------------------------------------------------------------------------
# Tuning: the same budget and the same time folds for every candidate
# --------------------------------------------------------------------------------------


@dataclass
class Tuned:
    params: dict[str, Any]
    n_trees: int | None  # from early stopping; None for models without it
    score: float  # mean PR-AUC over the time folds
    # For the dashboard's model selection page: every trial's score, the best trial's
    # score on each fold, and how much each setting mattered (Optuna's fANOVA).
    history: list[float] = field(default_factory=list)
    fold_scores: list[float] = field(default_factory=list)
    param_importance: dict[str, float] = field(default_factory=dict)


def tune(
    cls: type[Candidate],
    folds: Folds,
    n_trials: int,
    seed: int,
    on_trial: Callable[[int, dict[str, Any], float], None] | None = None,
) -> Tuned:
    """Search a candidate's settings with Optuna (TPE).

    Objective: mean PR-AUC over expanding time folds. One validation window has only
    about 250 fraud cases, so its PR-AUC moves by a few points by luck alone;
    averaging two windows makes the search chase signal instead of noise.
    """

    def objective(trial: optuna.Trial) -> float:
        cand = cls(seed)
        params = cand.suggest(trial)
        pr_aucs, iterations = [], []
        for train_df, valid_df in folds:
            cand.fit(train_df, valid_df, params)
            y = valid_df["is_fraud"].to_numpy(dtype=int)
            pr_aucs.append(ranking_metrics(y, cand.predict(valid_df))["pr_auc"])
            if cand.best_iteration is not None:
                iterations.append(cand.best_iteration)
        score = float(np.mean(pr_aucs))
        trial.set_user_attr("n_trees", int(np.mean(iterations)) if iterations else None)
        trial.set_user_attr("params", params)
        trial.set_user_attr("fold_scores", [float(v) for v in pr_aucs])
        if on_trial is not None:
            on_trial(trial.number, params, score)
        return score

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed))
    study.optimize(objective, n_trials=n_trials)
    best = study.best_trial
    importance: dict[str, float] = {}
    with contextlib.suppress(Exception):  # needs a few trials with different settings
        importance = {
            k: float(v) for k, v in optuna.importance.get_param_importances(study).items()
        }
    return Tuned(
        best.user_attrs["params"],
        best.user_attrs["n_trees"],
        float(best.value or 0.0),
        history=[float(t.value) for t in study.trials if t.value is not None],
        fold_scores=list(best.user_attrs["fold_scores"]),
        param_importance=importance,
    )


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
class Scored:
    """One model's calibrated scores, its threshold, and how it did."""

    name: str
    tuning_score: float
    params: dict[str, Any]
    calibrator: PlattCalibrator | None
    raw_valid: np.ndarray
    raw_test: np.ndarray
    p_valid: np.ndarray
    p_test: np.ndarray
    threshold: float
    estimator: Candidate | None = None


@dataclass
class TrainResult:
    model: ReturnRiskModel
    winner: str
    split: Split
    ranking: pd.DataFrame  # one row per model
    calibration: pd.DataFrame
    costs: pd.DataFrame
    pattern_recall: pd.DataFrame
    importance: pd.DataFrame
    examples: pd.DataFrame
    params: dict[str, dict[str, Any]]
    # Every trained model (the winner too), for side-by-side comparison in the dashboard.
    # Only `model` makes decisions.
    comparison: dict[str, ReturnRiskModel] = field(default_factory=dict)
    # Raw material for the evaluation report (model/evaluation.py).
    scored: dict[str, Scored] = field(default_factory=dict)
    tuning: dict[str, Tuned] = field(default_factory=dict)
    shap_sample: pd.DataFrame | None = None
    shap_values: np.ndarray | None = None


def _prefixed(prefix: str, d: dict[str, float]) -> dict[str, float]:
    return {f"{prefix}_{k}": v for k, v in d.items()}


def _calibrate_and_threshold(
    name: str,
    raw_va: np.ndarray,
    raw_te: np.ndarray,
    va: pd.DataFrame,
    cost: CostModel,
    **kw: Any,
) -> Scored:
    y_va = va["is_fraud"].to_numpy(dtype=int)
    cal = PlattCalibrator().fit(raw_va, y_va)
    p_va, p_te = cal.predict(raw_va), cal.predict(raw_te)
    threshold, _ = best_threshold(y_va, p_va, va["refund_amount"].to_numpy(dtype=float), cost)
    return Scored(
        name=name,
        calibrator=cal,
        raw_valid=raw_va,
        raw_test=raw_te,
        p_valid=p_va,
        p_test=p_te,
        threshold=threshold,
        **kw,
    )


def train(frame: pd.DataFrame, cfg: TrainConfig, tracker: Tracker | None = None) -> TrainResult:
    tracker = tracker or Tracker(None)
    split = time_split(frame, cfg.split)
    folds = time_folds(frame, cfg.split.tuning_cuts())
    tr, va, te = split.train, split.valid, split.test
    y_va, y_te = va["is_fraud"].to_numpy(dtype=int), te["is_fraud"].to_numpy(dtype=int)
    refund_te = te["refund_amount"].to_numpy(dtype=float)
    log.info("train %d, valid %d, test %d returns", len(tr), len(va), len(te))

    # Reference points.
    rules_va = score_all(va)["rule_score"].to_numpy() / 100
    rules_te = score_all(te)["rule_score"].to_numpy() / 100
    rules = Scored(RULES, float("nan"), {}, None, rules_va, rules_te, rules_va, rules_te, 0.705)
    logistic = fit_logistic(tr, cfg.seed)
    logit_scored = _calibrate_and_threshold(
        LOGISTIC,
        predict_logistic(logistic, va),
        predict_logistic(logistic, te),
        va,
        cfg.cost,
        tuning_score=float("nan"),
        params={},
        estimator=LogisticReference(logistic, cfg.seed),
    )

    # The race: same folds, same budget.
    candidates: list[Scored] = []
    tuning: dict[str, Tuned] = {}
    for cls in cfg.candidates:
        log.info("tuning %s (%d trials)", cls.name, cfg.n_trials)
        with tracker.run(f"{cls.name} search"):

            def on_trial(number: int, params: dict[str, Any], score: float) -> None:
                with tracker.run(f"{cls.name} trial {number:03d}"):  # noqa: B023
                    tracker.log(params=params, metrics={"mean_fold_pr_auc": score})

            tuned = tune(cls, folds, cfg.n_trials, cfg.seed, on_trial)
            tuning[cls.name] = tuned
            cand = cls(cfg.seed)
            final = cand.final_params(tuned.params, tuned.n_trees)
            cand.fit(tr, None, final)
            scored = _calibrate_and_threshold(
                cls.name,
                cand.predict(va),
                cand.predict(te),
                va,
                cfg.cost,
                tuning_score=tuned.score,
                params=final,
                estimator=cand,
            )
            tracker.log(
                params=final,
                metrics={
                    "tuning_score": tuned.score,
                    **_prefixed("test", ranking_metrics(y_te, scored.p_test)),
                },
            )
        candidates.append(scored)

    # Choose on validation evidence only.
    best = max(candidates, key=lambda s: s.tuning_score)
    log.info("winner: %s (tuning PR-AUC %.3f)", best.name, best.tuning_score)
    everyone = [rules, logit_scored, *candidates]

    rows = {}
    for s in everyone:
        lo, hi = bootstrap_pr_auc_ci(y_te, s.p_test, seed=cfg.seed)
        rows[s.name] = {
            "tuning_score": s.tuning_score,
            **_prefixed("valid", ranking_metrics(y_va, s.p_valid)),
            **_prefixed("test", ranking_metrics(y_te, s.p_test)),
            "test_pr_auc_low": lo,
            "test_pr_auc_high": hi,
        }
    ranking = pd.DataFrame(rows).T

    calibration = pd.DataFrame(
        {
            "Before calibration": probability_metrics(y_te, best.raw_test),
            "After calibration": probability_metrics(y_te, best.p_test),
        }
    ).T

    # Money: each model at its own threshold, chosen on valid and applied unchanged.
    policies: dict[str, np.ndarray] = {
        "Approve everything (no screening)": np.zeros(len(te), dtype=bool),
        "Rules: hold High band": rules_te * 100 > 70,
        "Rules: hold Medium and High": rules_te * 100 > 40,
    }
    for s in [logit_scored, *candidates]:
        policies[f"{s.name}: hold if p >= {s.threshold:.2f}"] = s.p_test >= s.threshold
    policies[f"{best.name}: hold if expected loss > cost of holding"] = expected_value_flags(
        best.p_test, refund_te, cfg.cost
    )
    costs = pd.DataFrame(
        {name: decision_cost(y_te, refund_te, f, cfg.cost) for name, f in policies.items()}
    ).T
    costs["saving_vs_no_screening"] = costs["total_cost"].iloc[0] - costs["total_cost"]

    best_flags = best.p_test >= best.threshold
    pattern_recall = pd.DataFrame(
        {
            pattern: {
                "fraud returns": int((m := (te["fraud_pattern"] == pattern).to_numpy()).sum()),
                "rules High band": float((rules_te[m] * 100 > 70).mean()) if m.any() else 0.0,
                "model": float(best_flags[m].mean()) if m.any() else 0.0,
            }
            for pattern in FRAUD_PATTERNS
        }
    ).T

    assert best.estimator is not None  # noqa: S101  (candidates always carry one)
    sample = te.sample(min(len(te), 1000), random_state=cfg.seed)
    shap_values = best.estimator.contributions(sample)
    importance = global_importance(shap_values, MODEL_FEATURES)
    top = np.argsort(-best.p_test, kind="stable")[:3]
    examples = te.iloc[top][["return_id", "refund_amount", "is_fraud", "fraud_pattern"]].copy()
    examples["fraud_probability"] = best.p_test[top]
    examples["reasons"] = reason_codes(
        te.iloc[top], best.estimator.contributions(te.iloc[top]), MODEL_FEATURES
    )

    assert best.calibrator is not None  # noqa: S101
    model = ReturnRiskModel(
        estimator=best.estimator,
        calibrator=best.calibrator,
        features=list(MODEL_FEATURES),
        threshold=best.threshold,
        cost=cfg.cost,
        metadata={
            "model_family": best.name,
            "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "train_rows": len(tr),
            "split": asdict(cfg.split),
            "params": best.params,
            "tuning_pr_auc": best.tuning_score,
            "test_pr_auc": float(rows[best.name]["test_pr_auc"]),
        },
    )
    comparison = {}
    for s in [logit_scored, *candidates]:
        assert s.estimator is not None and s.calibrator is not None  # noqa: S101
        comparison[s.name] = ReturnRiskModel(
            estimator=s.estimator,
            calibrator=s.calibrator,
            features=list(MODEL_FEATURES),
            threshold=s.threshold,
            cost=cfg.cost,
            metadata={
                "model_family": s.name,
                "trained_at": model.metadata["trained_at"],
                "tuning_pr_auc": None if np.isnan(s.tuning_score) else s.tuning_score,
                "test_pr_auc": float(rows[s.name]["test_pr_auc"]),
                "is_winner": s.name == best.name,
            },
        )
    return TrainResult(
        model=model,
        winner=best.name,
        split=split,
        ranking=ranking,
        calibration=calibration,
        costs=costs,
        pattern_recall=pattern_recall,
        importance=importance,
        examples=examples,
        params={s.name: s.params for s in candidates},
        comparison=comparison,
        scored={s.name: s for s in everyone},
        tuning=tuning,
        shap_sample=sample,
        shap_values=shap_values,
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
    w = res.winner
    lines = [
        "# Phase 2 model results",
        "",
        "Generated by `uv run python -m returnguard_ml.model.train` on the seeded simulated",
        f"data. Train: returns before {cfg.split.valid_start}. Valid (calibration and",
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
        f"## Winner: {w}",
        "",
        f"Four candidates (Random Forest, LightGBM, XGBoost, CatBoost) each got {cfg.n_trials}",
        "Optuna trials on the same expanding time folds (train before Dec 2017 / validate",
        "Dec to Feb, and train before Mar 2018 / validate Mar to May). The winner is the one",
        "with the best mean PR-AUC on those folds (the tuning score). The test months play",
        "no part in the choice, so the test numbers below stay an honest estimate.",
        "",
        "## Ranking quality",
        "",
        "| Model | Tuning score | Test PR-AUC (95% CI) | Test ROC-AUC |"
        " Recall at 80% precision | Precision in top 5% |",
        "|---|---|---|---|---|---|",
    ]
    for name, r in res.ranking.iterrows():
        label = f"**{name}** (winner)" if name == w else str(name)
        lines.append(
            f"| {label} | {_fmt(r['tuning_score'], 'num')} | {_fmt(r['test_pr_auc'], 'num')} "
            f"({_fmt(r['test_pr_auc_low'], 'num')} to {_fmt(r['test_pr_auc_high'], 'num')}) | "
            f"{_fmt(r['test_roc_auc'], 'num')} | {_fmt(r['test_recall_at_80_precision'], 'pct')}"
            f" | {_fmt(r['test_precision_top_5pct'], 'pct')} |"
        )
    lines += [
        "",
        "A random model scores PR-AUC equal to the fraud rate (about 0.11). The rule",
        "baseline and logistic regression are reference points, not candidates. The",
        "interval comes from 300 bootstrap resamples of the test returns: where two",
        "intervals overlap a lot, the gap between those models may be luck.",
        "",
        "## Money on the test months (R$)",
        "",
        "Assumed costs: a missed fraud loses its refund, every hold costs "
        f"R$ {m.cost.review_cost:.0f} of analyst time, and holding an honest return costs another "
        f"R$ {m.cost.honest_friction_cost:.0f} in customer goodwill. Each model's threshold was"
        " chosen on the valid months, then applied unchanged.",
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
        "months means something different in the test months. The models use the two",
        "stable rows instead; see `DRIFTING_FEATURES` in `model/dataset.py`.",
        "",
        f"## Calibration of the winner ({w}) on the test months",
        "",
        "| | Brier score | Expected calibration error | Mean predicted | Actual fraud rate |",
        "|---|---|---|---|---|",
    ]
    for name, r in res.calibration.iterrows():
        lines.append(
            f"| {name} | {_fmt(r['brier'], 'num')} | {_fmt(r['ece'], 'num')} | "
            f"{_fmt(r['mean_predicted'], 'pct')} | {_fmt(r['actual_rate'], 'pct')} |"
        )
    lines += [
        "",
        "## Share of each fraud pattern caught (test months)",
        "",
        f"| Pattern | Fraud returns | Rules: High band | {w} at its threshold |",
        "|---|---|---|---|",
    ]
    for name, r in res.pattern_recall.iterrows():
        lines.append(
            f"| {name} | {int(r['fraud returns'])} | {_fmt(r['rules High band'], 'pct')} | "
            f"{_fmt(r['model'], 'pct')} |"
        )
    lines += [
        "",
        "## What drives the winner (mean absolute SHAP value, test months)",
        "",
        "| Rank | Feature | Mean abs SHAP |",
        "|---|---|---|",
    ]
    for i, r in res.importance.head(12).iterrows():
        lines.append(f"| {int(str(i)) + 1} | `{r['feature']}` | {r['mean_abs_shap']:.3f} |")
    lines += ["", "## Reason codes for the three riskiest test returns", ""]
    for _, r in res.examples.iterrows():
        truth = f"fraud ({r['fraud_pattern']})" if r["is_fraud"] else "labelled honest"
        lines.append(
            f"- **{r['return_id']}**, refund R$ {r['refund_amount']:,.2f}, "
            f"p = {r['fraud_probability']:.2f}, actually {truth}: " + "; ".join(r["reasons"])
        )
    lines += ["", "## Tuned settings per candidate", ""]
    for name, params in res.params.items():
        lines += [
            f"**{name}**",
            "",
            "```",
            *(f"{k} = {v}" for k, v in sorted(params.items())),
            "```",
            "",
        ]
    return "\n".join(lines).rstrip("\n") + "\n"


def model_slug(name: str) -> str:
    """'Random Forest' -> 'random-forest' (the file name in models/compare/)."""
    return "-".join(name.lower().split())


def save_comparison(models: dict[str, ReturnRiskModel], directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("*.joblib"):
        old.unlink()  # a model family dropped from the race must not linger
    for name, m in models.items():
        m.save(directory / f"{model_slug(name)}.joblib")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--trials", type=int, default=TrainConfig.n_trials)
    parser.add_argument("--out", type=Path, default=RESULTS_DIR / "model_comparison.md")
    parser.add_argument("--model", type=Path, default=MODELS_DIR / "returnguard_model.joblib")
    parser.add_argument(
        "--compare-dir",
        type=Path,
        default=MODELS_DIR / "compare",
        help="where every trained model is saved for the dashboard's model comparison",
    )
    parser.add_argument(
        "--report-json",
        type=Path,
        default=MODELS_DIR / "evaluation_report.json",
        help="curves, tuning history and experiments for the dashboard's model selection page",
    )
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
        save_comparison(res.comparison, args.compare_dir)
        write_report_json(build_report(res, cfg), args.report_json)
        tracker.log(
            params={"winner": res.winner, "threshold": res.model.threshold},
            metrics={str(k): float(v) for k, v in res.ranking.T[res.winner].items()},
            artifacts=[args.out, args.model],
        )
    print(text)
    print(f"Winner: {res.winner}. Model saved to {args.model}")


if __name__ == "__main__":
    main()
