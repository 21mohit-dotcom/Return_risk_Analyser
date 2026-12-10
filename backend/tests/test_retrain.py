"""The feedback loop: analyst verdicts become labels, champion vs challenger, promotion."""

from __future__ import annotations

import copy
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest
from returnguard_ml.model.dataset import build_model_frame, load_tables
from returnguard_ml.model.predict import ReturnRiskModel
from sqlalchemy import select

import app.ml.retrain as retrain_mod
from app.api.deps import get_scorer
from app.db.session import SessionLocal
from app.jobs.retrain import NotEnoughLabelsError, run
from app.jobs.score_returns import score_since
from app.ml.retrain import (
    GateCheck,
    RetrainConfig,
    attach_labels,
    customer_hash,
    label_conflicts,
    promotion_decision,
    retrain,
    split,
)
from app.ml.scorer import ReturnScorer
from app.models import ReviewCase, User
from app.services.retraining import load_runs
from app.services.review import decide
from tests.conftest import login, make_client

PARAMS = {"n_estimators": 60, "depth": 3, "learning_rate": 0.1}


@pytest.fixture(scope="module")
def frame(dataset_dir: Path) -> pd.DataFrame:
    return build_model_frame(load_tables(dataset_dir))


@pytest.fixture(scope="module")
def midpoint(frame: pd.DataFrame) -> str:
    return str(frame["requested_at"].sort_values().iloc[len(frame) // 2].date())


@pytest.fixture
def champion(tiny_model: ReturnRiskModel, midpoint: str) -> ReturnRiskModel:
    model = copy.deepcopy(tiny_model)
    model.metadata.update({"params": PARAMS, "split": {"test_start": midpoint}})
    return model


NO_VERDICTS = pd.DataFrame(columns=["return_id", "is_fraud", "decided_at"])


def _labels(frame: pd.DataFrame) -> pd.DataFrame:
    return frame[["return_id", "is_fraud"]].astype({"is_fraud": bool})


# --------------------------------------------------------------------------------------
# Labels and splits (no database)
# --------------------------------------------------------------------------------------


def test_analyst_verdict_overrides_inspection_and_adds_unlabelled_returns() -> None:
    frame = pd.DataFrame(
        {
            "return_id": [1, 2, 3, 4],
            "customer_id": [1, 1, 2, 3],
            "inspected_at": [
                pd.Timestamp("2018-01-08"),
                pd.NaT,
                pd.NaT,
                pd.Timestamp("2018-01-09"),
            ],
            "is_fraud": 0,
        }
    )
    inspection = pd.DataFrame({"return_id": [1, 2, 4], "is_fraud": [False, True, True]})
    analyst = pd.DataFrame(
        {"return_id": [1, 3], "is_fraud": [True, False], "decided_at": [datetime(2026, 1, 1)] * 2}
    )
    out = attach_labels(frame, inspection, analyst).set_index("return_id")
    # 1: analyst says fraud, inspection said honest -> analyst wins
    assert out.loc[1, "is_fraud"] == 1 and out.loc[1, "label_source"] == "analyst"
    # 2: not inspected yet and no verdict -> no label, dropped
    assert 2 not in out.index
    # 3: a brand-new return that only an analyst has labelled
    assert out.loc[3, "is_fraud"] == 0 and out.loc[3, "label_source"] == "analyst"
    assert out.loc[4, "label_source"] == "inspection"
    assert label_conflicts(out.reset_index()) == 1


def test_holdout_is_recent_stable_and_split_by_customer(frame: pd.DataFrame, midpoint: str) -> None:
    labelled = attach_labels(
        frame, _labels(frame), pd.DataFrame(columns=["return_id", "is_fraud", "decided_at"])
    )
    cfg = RetrainConfig()
    parts = split(labelled, cfg, pd.Timestamp(midpoint))
    assert sum(len(p) for p in parts.values()) == len(labelled)
    assert (parts["holdout"]["requested_at"] >= pd.Timestamp(midpoint)).all()
    ids = [set(p["return_id"]) for p in parts.values()]
    assert not (ids[0] & ids[1] or ids[0] & ids[2] or ids[1] & ids[2])
    # A customer's recent returns are all holdout or all not.
    recent_train = parts["train"][parts["train"]["requested_at"] >= pd.Timestamp(midpoint)]
    assert not set(recent_train["customer_id"]) & set(parts["holdout"]["customer_id"])
    # Same holdout on every run.
    again = split(labelled, cfg, pd.Timestamp(midpoint))
    assert again["holdout"]["return_id"].tolist() == parts["holdout"]["return_id"].tolist()
    h = customer_hash(pd.Series(range(1, 2001)), 42)
    assert 0.4 < (h < 0.5).mean() < 0.6


@pytest.mark.parametrize(
    ("chal_pr", "chal_cost", "promoted"),
    [(0.70, 100.0, True), (0.698, 100.0, True), (0.69, 90.0, False), (0.75, 101.0, False)],
)
def test_promotion_gate(chal_pr: float, chal_cost: float, promoted: bool) -> None:
    ok, checks = promotion_decision(
        {"pr_auc": 0.70, "total_cost": 100.0},
        {"pr_auc": chal_pr, "total_cost": chal_cost},
        RetrainConfig(max_pr_auc_drop=0.005),
    )
    assert ok is promoted
    assert [c.name for c in checks] == ["pr_auc", "cost"]


def test_retrain_fits_a_challenger_of_the_same_family(
    champion: ReturnRiskModel, frame: pd.DataFrame, midpoint: str
) -> None:
    out = retrain(
        champion,
        frame,
        _labels(frame),
        pd.DataFrame(columns=["return_id", "is_fraud", "decided_at"]),
    )
    assert type(out.challenger.estimator) is type(champion.estimator)
    assert out.challenger.metadata["source"] == "retraining"
    assert out.challenger.metadata["holdout_from"] == midpoint
    assert 0 < out.challenger.threshold <= 1.01
    for m in (out.champion_metrics, out.challenger_metrics):
        assert 0 <= m["pr_auc"] <= 1 and m["total_cost"] >= 0
        assert m["fraud_caught"] + m["fraud_missed"] == out.rows["holdout"]["fraud"]
        assert m["held"] == m["fraud_caught"] + m["false_alarms"]
    assert out.rows["holdout"]["rows"] > 0 and out.rows["train"]["rows"] > 0


# --------------------------------------------------------------------------------------
# Hot reload of a promoted model file
# --------------------------------------------------------------------------------------


def test_api_picks_up_a_replaced_model_file(tmp_path: Path, champion: ReturnRiskModel) -> None:
    path = tmp_path / "model.joblib"
    champion.save(path)
    state = SimpleNamespace(scorer=ReturnScorer.from_path(path, 0.5))
    request: Any = SimpleNamespace(app=SimpleNamespace(state=state))
    first = get_scorer(request)
    assert get_scorer(request) is first  # unchanged file: no reload
    replacement = copy.deepcopy(champion)
    replacement.threshold = 0.42
    replacement.save(path)
    import os

    os.utime(path, (1, 1))  # make sure the change is visible even on coarse clocks
    reloaded = get_scorer(request)
    assert reloaded is not first and reloaded.threshold == 0.42


# --------------------------------------------------------------------------------------
# The job and the endpoint, on Postgres
# --------------------------------------------------------------------------------------


@pytest.mark.integration
def test_retrain_job_records_runs_and_promotes(
    seeded_db: Path,
    champion: ReturnRiskModel,
    midpoint: str,
    tmp_path: Path,
    fake_cache: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_path = tmp_path / "returnguard_model.joblib"
    champion.save(model_path)
    scorer = ReturnScorer.from_path(model_path, 0.5)
    with SessionLocal() as db:
        score_since(db, scorer, datetime.fromisoformat(midpoint), replace=True)
        analyst = db.scalar(select(User).where(User.role == "analyst"))
        assert analyst is not None
        case_ids = db.scalars(select(ReviewCase.id).order_by(ReviewCase.id)).all()
        assert case_ids, "the tiny model should hold some returns"
        for i, cid in enumerate(case_ids):
            decide(db, cid, analyst, "fraud" if i % 2 else "legit", None)

        cfg = RetrainConfig(min_new_labels=1, calibration_share=0.4)  # tiny fake dataset
        dry = run(db, model_path, cfg, dry_run=True)
        assert dry.outcome == "dry_run" and dry.analyst_labels == len(case_ids)
        assert not (tmp_path / "retraining" / "runs.json").exists()

        monkeypatch.setattr(
            retrain_mod,
            "promotion_decision",
            lambda *a: (True, [GateCheck("pr_auc", True, "ok"), GateCheck("cost", True, "ok")]),
        )
        first = run(db, model_path, cfg)
        assert first.outcome == "promoted"
        assert (tmp_path / "retraining" / "archive" / f"{first.champion.version}.joblib").exists()
        live = ReturnRiskModel.load(model_path)
        assert live.metadata["source"] == "retraining"
        assert live.metadata["retrained_from"] == first.champion.version

        with pytest.raises(NotEnoughLabelsError):
            run(db, model_path, cfg)  # no verdicts since the last run

        monkeypatch.setattr(
            retrain_mod,
            "promotion_decision",
            lambda *a: (
                False,
                [GateCheck("pr_auc", False, "worse"), GateCheck("cost", True, "ok")],
            ),
        )
        second = run(db, model_path, cfg, force=True)
        assert second.outcome == "kept" and second.id == 2
        assert second.champion.version == first.challenger.version
        assert not (tmp_path / "retraining" / "candidate.joblib").exists()

    runs = load_runs(tmp_path / "retraining" / "runs.json")
    assert [r.outcome for r in runs] == ["promoted", "kept"]
    json.loads((tmp_path / "retraining" / "runs.json").read_text())  # valid JSON

    from app.core.config import settings

    monkeypatch.setattr(settings, "model_path", model_path)
    with make_client(ReturnScorer.from_path(model_path, 0.5), fake_cache) as client:
        r = client.get("/api/v1/model/retraining", headers=login(client))
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["live"]["source"] == "retraining"
        assert body["labels"]["total"] == len(case_ids)
        assert body["labels"]["since_last_run"] == 0
        assert [x["id"] for x in body["runs"]] == [2, 1]
