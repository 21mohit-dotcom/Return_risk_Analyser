import numpy as np
import pytest

from returnguard_ml.model.metrics import (
    CostModel,
    best_threshold,
    bootstrap_pr_auc_ci,
    decision_cost,
    expected_calibration_error,
    expected_value_flags,
    probability_metrics,
    ranking_metrics,
)

COST = CostModel(review_cost=10.0, honest_friction_cost=20.0)


def test_decision_cost_adds_up() -> None:
    y = np.array([1, 1, 0, 0])
    refund = np.array([100.0, 50.0, 80.0, 30.0])
    flagged = np.array([True, False, True, False])
    c = decision_cost(y, refund, flagged, COST)
    assert c["fraud_refunds_lost"] == 50
    assert c["fraud_refunds_saved"] == 100
    assert c["review_cost"] == 20  # two holds
    assert c["friction_cost"] == 20  # one honest customer held
    assert c["total_cost"] == 90
    assert c["precision"] == 0.5
    assert c["recall"] == 0.5


def test_best_threshold_separates_clean_scores() -> None:
    y = np.array([0, 0, 0, 1, 1])
    p = np.array([0.1, 0.2, 0.3, 0.8, 0.9])
    refund = np.full(5, 100.0)
    t, cost = best_threshold(y, p, refund, COST)
    assert 0.3 < t <= 0.8
    assert cost == 20  # two reviews, nothing missed


def test_best_threshold_can_choose_to_hold_nothing() -> None:
    # Refunds this small are not worth an analyst's time.
    y = np.array([0, 1])
    t, cost = best_threshold(y, np.array([0.4, 0.6]), np.array([1.0, 1.0]), COST)
    assert t > 1
    assert cost == 1


def test_expected_value_rule_uses_refund_size() -> None:
    p = np.array([0.3, 0.3])
    flags = expected_value_flags(p, np.array([20.0, 500.0]), COST)
    assert flags.tolist() == [False, True]


def test_calibration_error() -> None:
    y = np.array([0] * 80 + [1] * 20)
    assert expected_calibration_error(y, np.full(100, 0.2)) == pytest.approx(0.0)
    assert expected_calibration_error(y, np.full(100, 0.7)) == pytest.approx(0.5)
    assert probability_metrics(y, np.full(100, 0.2))["brier"] == pytest.approx(0.16)


def test_ranking_metrics_perfect_and_single_class() -> None:
    y = np.array([0] * 30 + [1] * 10)
    perfect = ranking_metrics(y, y.astype(float))
    assert perfect["pr_auc"] == pytest.approx(1.0)
    assert perfect["recall_at_80_precision"] == pytest.approx(1.0)
    assert np.isnan(ranking_metrics(np.zeros(5), np.arange(5.0))["pr_auc"])


def test_bootstrap_interval_brackets_the_estimate() -> None:
    rng = np.random.default_rng(1)
    y = (rng.random(400) < 0.2).astype(int)
    p = np.clip(y * 0.4 + rng.random(400) * 0.6, 0, 1)
    lo, hi = bootstrap_pr_auc_ci(y, p, n=100)
    point = ranking_metrics(y, p)["pr_auc"]
    assert lo <= point <= hi
    assert np.isnan(bootstrap_pr_auc_ci(np.zeros(5), np.arange(5.0), n=5)[0])
