"""Drift (PSI) and API health for the System health page."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.core import metrics
from app.services import monitoring
from app.services.monitoring import categorical_psi, compute_drift, numeric_psi, psi


def test_psi_is_zero_for_identical_distributions() -> None:
    shares = np.array([0.2, 0.3, 0.5])
    assert psi(shares, shares) == pytest.approx(0.0)


def test_psi_grows_with_the_shift() -> None:
    rng = np.random.default_rng(0)
    ref = pd.Series(rng.normal(0, 1, 5000))
    small = numeric_psi(ref, pd.Series(rng.normal(0.1, 1, 5000)))
    large = numeric_psi(ref, pd.Series(rng.normal(1.0, 1, 5000)))
    assert small < monitoring.PSI_WATCH < monitoring.PSI_DRIFT < large


def test_psi_handles_empty_bins_and_new_categories() -> None:
    ref = pd.Series(["card"] * 90 + ["boleto"] * 10)
    cur = pd.Series(["card"] * 50 + ["voucher"] * 50)  # boleto gone, voucher new
    assert np.isfinite(categorical_psi(ref, cur))
    assert categorical_psi(ref, cur) > monitoring.PSI_DRIFT


def _scores(
    n: int, start: datetime, days: int, score: int, price: float
) -> list[dict[str, object]]:
    rng = np.random.default_rng(n + score)
    return [
        {
            "score": int(np.clip(rng.normal(score, 8), 0, 100)),
            "band": "high" if score > 70 else "low",
            "model_version": "m1",
            "features": {"price": float(rng.normal(price, 10)), "reason": "defective"},
            "requested_at": start + timedelta(days=days * i / n),
        }
        for i in range(n)
    ]


def test_stable_periods_are_stable() -> None:
    t0 = datetime(2018, 1, 1)
    frame = pd.DataFrame(_scores(3000, t0, 120, 30, 100))
    report = compute_drift(frame, reference_days=60, window_days=30, min_returns=50)
    assert report.status == "stable"
    assert report.score_status == "stable"
    assert len(report.score_bins) == 10
    assert sum(b.reference_share for b in report.score_bins) == pytest.approx(1.0, abs=1e-3)


def test_shifted_inputs_and_scores_are_drift() -> None:
    t0 = datetime(2018, 1, 1)
    frame = pd.DataFrame(
        _scores(300, t0, 60, 25, 100) + _scores(200, t0 + timedelta(days=90), 30, 60, 300)
    )
    report = compute_drift(frame, reference_days=60, window_days=30, min_returns=50)
    assert report.status == "drift"
    assert report.features[0].name == "price"  # most drifted first
    assert report.features[0].status == "drift"
    assert "Drift" in report.summary


def test_too_few_returns_says_so() -> None:
    frame = pd.DataFrame(_scores(30, datetime(2018, 1, 1), 100, 30, 100))
    report = compute_drift(frame, reference_days=60, window_days=30, min_returns=50)
    assert report.status == "not_enough_data"
    assert report.features == []


def test_quiet_window_is_widened() -> None:
    t0 = datetime(2018, 1, 1)
    frame = pd.DataFrame(
        _scores(300, t0, 60, 30, 100)
        + _scores(200, t0 + timedelta(days=61), 50, 30, 100)
        + _scores(10, t0 + timedelta(days=112), 20, 30, 100)
    )
    report = compute_drift(frame, reference_days=60, window_days=30, min_returns=100)
    assert report.current is not None and report.current.returns >= 100
    assert any("widened" in note for note in report.notes)


def test_health_findings_in_plain_words() -> None:
    status, findings = monitoring._health_findings(1000, 80, 0.08, 120.0, 0, 0)
    assert status == "problem" and "80 of 1,000 requests failed" in findings[0]
    status, findings = monitoring._health_findings(1000, 0, 0.0, 450.0, 12, 0)
    assert status == "warning" and len(findings) == 2
    assert monitoring._health_findings(0, 0, 0.0, None, 0, 0)[0] == "idle"
    assert monitoring._health_findings(50, 0, 0.0, 40.0, 0, 0)[0] == "healthy"


@pytest.mark.integration
def test_monitoring_endpoints(api: TestClient) -> None:
    from tests.conftest import login

    assert api.get("/api/v1/monitoring/api").status_code == 401
    headers = login(api)
    metrics.RECENT.clear()
    api.get("/api/v1/customers", headers=headers)
    health = api.get("/api/v1/monitoring/api", headers=headers).json()
    assert health["requests"] >= 1
    assert len(health["per_minute"]) == 60
    assert health["scorer"] == "model"

    drift = api.get("/api/v1/monitoring/drift?refresh=true", headers=headers).json()
    assert drift["status"] in {"stable", "watch", "drift", "not_enough_data"}
    assert drift["thresholds"] == {"watch": 0.1, "drift": 0.25}
