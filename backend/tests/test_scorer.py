"""Unit tests for scoring pieces that need no database."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from returnguard_ml.features import is_vague
from returnguard_ml.model.dataset import build_model_frame, load_tables
from returnguard_ml.model.predict import ReturnRiskModel
from returnguard_ml.scoring.rules import Rule, default_rules

from app.ml.features import feature_snapshot, rule_context
from app.ml.scorer import RULES_VERSION, ReturnScorer, probability_to_score, rules_from_rows
from app.services.customer_features import VAGUE_TEXTS


@pytest.fixture(scope="module")
def frame(dataset_dir: Path) -> pd.DataFrame:
    return build_model_frame(load_tables(dataset_dir))


def test_score_bands_line_up_with_the_cost_threshold() -> None:
    high, medium = 0.2, 0.1
    assert probability_to_score(0.0, high, medium) == 0
    assert probability_to_score(medium - 1e-6, high, medium) <= 40
    assert probability_to_score(medium, high, medium) == 41
    assert probability_to_score(high - 1e-6, high, medium) <= 70
    assert probability_to_score(high, high, medium) == 71
    assert probability_to_score(1.0, high, medium) == 100


def test_score_keeps_the_order_of_probabilities() -> None:
    ps = [i / 200 for i in range(201)]
    scores = [probability_to_score(p, 0.2, 0.1) for p in ps]
    assert scores == sorted(scores)


def test_admin_rule_settings_are_applied() -> None:
    rules = rules_from_rows([("vague_reason", 99, True), ("new_account", 10, False)])
    by_name = {r.name: r for r in rules}
    assert by_name["vague_reason"].weight == 99
    assert "new_account" not in by_name  # switched off
    assert len(rules) == len(default_rules()) - 1


def test_model_scores_with_reasons(model_scorer: ReturnScorer, frame: pd.DataFrame) -> None:
    results = model_scorer.score_frame(frame.head(20), lambda: [])
    assert all(r.scorer == "model" for r in results)
    assert all(0 <= r.score <= 100 and len(r.reasons) <= 3 for r in results)
    assert {r.band for r in results} <= {"low", "medium", "high"}


def test_missing_model_falls_back_to_rules(tmp_path: Path, frame: pd.DataFrame) -> None:
    scorer = ReturnScorer.from_path(tmp_path / "nope.joblib", 0.5)
    assert not scorer.model_loaded
    assert scorer.version == RULES_VERSION
    result = scorer.score_frame(frame.head(3), default_rules)
    assert all(r.scorer == "rules" and r.fraud_probability is None for r in result)


def test_crashing_model_falls_back_to_rules(
    tiny_model: ReturnRiskModel, frame: pd.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    scorer = ReturnScorer(tiny_model, "v", 0.5)

    def boom(_: pd.DataFrame) -> pd.DataFrame:
        raise RuntimeError("library crashed")

    monkeypatch.setattr(tiny_model, "decide", boom)
    called: list[int] = []

    def rules() -> list[Rule]:
        called.append(1)
        return default_rules()

    result = scorer.score_frame(frame.head(2), rules)
    assert [r.scorer for r in result] == ["rules", "rules"]
    assert called == [1]  # rules were read only because they were needed


def test_model_file_round_trip(tiny_model: ReturnRiskModel, tmp_path: Path) -> None:
    path = tmp_path / "m.joblib"
    tiny_model.save(path)
    scorer = ReturnScorer.from_path(path, 0.5)
    assert scorer.model_loaded
    assert scorer.version.startswith("catboost-2026-01-01-")
    assert scorer.threshold == pytest.approx(0.3)


def test_feature_snapshot_and_rule_context(frame: pd.DataFrame) -> None:
    row = frame.iloc[0]
    snap = feature_snapshot(row)
    assert "returns_before" in snap and "account_age_days" not in snap
    ctx = rule_context(row)
    assert ctx.returns_before == int(row["returns_before"])


def test_sql_vague_list_matches_python_rule() -> None:
    assert all(is_vague(t) for t in VAGUE_TEXTS)
    assert not is_vague("the zip broke on day two")
