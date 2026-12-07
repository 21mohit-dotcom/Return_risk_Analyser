from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from returnguard_ml.data.simulate import SimConfig, load_olist, simulate
from returnguard_ml.model.dataset import build_model_frame
from returnguard_ml.model.predict import PlattCalibrator, ReturnRiskModel
from returnguard_ml.model.train import (
    Tracker,
    TrainConfig,
    TrainResult,
    model_slug,
    report,
    save_comparison,
    train,
)
from tests.conftest import write_fake_olist

# More abusers than the real config, so even this small fake dataset has fraud
# in every time window.
CFG = SimConfig(
    seed=5,
    n_customers=300,
    persona_shares={"honest": 0.7, "serial_returner": 0.1, "wardrobing": 0.08,
                    "item_swap": 0.06, "refund_not_returned": 0.06},
)  # fmt: skip
TRAIN_CFG = TrainConfig(n_trials=2)


@pytest.fixture(scope="module")
def frame(tmp_path_factory: pytest.TempPathFactory) -> pd.DataFrame:
    raw = write_fake_olist(tmp_path_factory.mktemp("olist_big"), n_orders=3000, seed=1)
    return build_model_frame(simulate(load_olist(raw, CFG), CFG).tables())


@pytest.fixture(scope="module")
def result(frame: pd.DataFrame) -> TrainResult:
    return train(frame, TRAIN_CFG)


def test_every_model_is_compared(result: TrainResult) -> None:
    assert list(result.ranking.index) == [
        "Rule baseline",
        "Logistic regression",
        "Random Forest",
        "LightGBM",
        "XGBoost",
        "CatBoost",
    ]
    assert result.ranking["test_pr_auc"].between(0, 1).all()


def test_winner_is_chosen_by_tuning_score_not_test(result: TrainResult) -> None:
    candidates = result.ranking.loc[["Random Forest", "LightGBM", "XGBoost", "CatBoost"]]
    assert result.winner == candidates["tuning_score"].astype(float).idxmax()
    assert result.model.metadata["model_family"] == result.winner
    assert set(result.params) == set(candidates.index)


def test_policies_are_costed(result: TrainResult) -> None:
    costs = result.costs
    assert costs["saving_vs_no_screening"].iloc[0] == 0
    assert (costs["total_cost"] >= 0).all()
    assert 0 <= result.model.threshold <= 1.01


def test_report_has_every_section(result: TrainResult) -> None:
    text = report(result, TRAIN_CFG)
    for heading in ("Ranking quality", "Drift check", "Calibration", "Money", "SHAP",
                    "Reason codes", "Tuned settings", "Winner:"):  # fmt: skip
        assert heading in text


def test_model_round_trip_and_decide(
    result: TrainResult, frame: pd.DataFrame, tmp_path: Path
) -> None:
    path = tmp_path / "model.joblib"
    result.model.save(path)
    loaded = ReturnRiskModel.load(path)
    sample = frame.tail(5)
    np.testing.assert_allclose(loaded.predict_proba(sample), result.model.predict_proba(sample))
    out = loaded.decide(sample)
    assert list(out.columns) == ["fraud_probability", "hold", "hold_expected_value", "reasons"]
    assert out["fraud_probability"].between(0, 1).all()
    assert all(isinstance(r, list) and len(r) <= 3 for r in out["reasons"])


def test_every_trained_model_is_saved_for_comparison(
    result: TrainResult, frame: pd.DataFrame, tmp_path: Path
) -> None:
    assert list(result.comparison) == [
        "Logistic regression", "Random Forest", "LightGBM", "XGBoost", "CatBoost",
    ]  # fmt: skip
    winner = result.comparison[result.winner]
    assert winner.metadata["is_winner"] and winner.threshold == result.model.threshold
    (tmp_path / "old-model.joblib").write_text("stale")
    save_comparison(result.comparison, tmp_path)
    files = sorted(p.name for p in tmp_path.glob("*.joblib"))
    assert files == sorted(f"{model_slug(n)}.joblib" for n in result.comparison)
    sample = frame.tail(3)
    for name in result.comparison:
        # Loaded in a fresh process the class must be importable (not from __main__).
        loaded = ReturnRiskModel.load(tmp_path / f"{model_slug(name)}.joblib")
        assert loaded.predict_proba(sample).shape == (3,)
        assert loaded.estimator.__class__.__module__ == "returnguard_ml.model.zoo"


def test_load_rejects_other_objects(tmp_path: Path) -> None:
    import joblib

    path = tmp_path / "other.joblib"
    joblib.dump({"not": "a model"}, path)
    with pytest.raises(TypeError):
        ReturnRiskModel.load(path)


def test_platt_calibration_is_monotonic() -> None:
    rng = np.random.default_rng(0)
    raw = rng.random(500)
    y = (rng.random(500) < raw**2).astype(int)
    cal = PlattCalibrator().fit(raw, y)
    out = cal.predict(np.linspace(0.01, 0.99, 20))
    assert np.all(np.diff(out) > 0)


def test_mlflow_tracking_logs_runs(frame: pd.DataFrame, tmp_path: Path) -> None:
    tracker = Tracker(tmp_path / "mlruns")
    with tracker.run("smoke"):
        tracker.log(params={"a": 1}, metrics={"m": 0.5, "bad": float("nan")})
    import mlflow

    runs = mlflow.search_runs(experiment_names=["returnguard-phase2"])
    assert len(runs) == 1
    assert runs["metrics.m"].iloc[0] == 0.5


def test_evaluation_report_is_complete_json(result: TrainResult, tmp_path: Path) -> None:
    import json

    from returnguard_ml.model.evaluation import build_report, write_report_json

    data = build_report(result, TRAIN_CFG)
    path = tmp_path / "report.json"
    write_report_json(data, path)  # allow_nan=False: fails on any NaN
    back = json.loads(path.read_text(encoding="utf-8"))
    assert back["winner"] == result.winner
    names = [m["name"] for m in back["models"]]
    assert names == list(result.ranking.index)
    roles = {m["name"]: m["role"] for m in back["models"]}
    assert roles[result.winner] == "winner" and roles["Logistic regression"] == "reference"
    winner = next(m for m in back["models"] if m["role"] == "winner")
    assert len(winner["tuning"]["history"]) == TRAIN_CFG.n_trials
    assert len(winner["pr_curve"]) == 51
    assert back["threshold"]["valid"] and back["calibration"]["after"]
    c = back["confusion"]
    assert c["tp"] + c["fp"] + c["fn"] + c["tn"] == len(result.split.test)
    assert back["patterns"] and back["logistic_weights"]
    assert len(back["experiments"]["class_weight"]["runs"]) == 3
    assert len(back["experiments"]["drift"]["runs"]) == 2
