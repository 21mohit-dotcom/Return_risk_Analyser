"""GET /metrics: Prometheus counters, route templates as labels, optional token."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core import metrics
from app.core.config import settings


def _value(body: str, line_start: str) -> float:
    for line in body.splitlines():
        if line.startswith(line_start):
            return float(line.rsplit(" ", 1)[1])
    return 0.0


def test_metrics_are_served_in_prometheus_format(client: TestClient) -> None:
    r = client.get("/metrics")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    assert "# TYPE returnguard_http_requests_total counter" in r.text
    assert "returnguard_model_info" in r.text


def test_requests_are_counted_by_route_template(client: TestClient) -> None:
    key = 'returnguard_http_requests_total{method="GET",route="unmatched",status="404"}'
    before = _value(client.get("/metrics").text, key)
    client.get("/no-such-page-1")
    client.get("/no-such-page-2")  # different URLs, one label: no label explosion
    after = _value(client.get("/metrics").text, key)
    assert after == before + 2


def test_template_keeps_the_api_prefix(client: TestClient) -> None:
    client.get("/api/v1/customers/123")  # 401: not logged in
    body = client.get("/metrics").text
    assert 'route="/api/v1/customers/{customer_id}",status="401"' in body


def test_health_and_metrics_are_not_counted(client: TestClient) -> None:
    client.get("/api/v1/health")
    client.get("/metrics")
    assert 'route="/api/v1/health"' not in client.get("/metrics").text


def test_recent_window_feeds_the_dashboard(client: TestClient) -> None:
    metrics.RECENT.clear()
    client.get("/api/v1/customers")
    records = metrics.RECENT.since(0)
    assert [(r.route, r.status) for r in records] == [("/api/v1/customers", 401)]


def test_metrics_token(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "metrics_token", "s3cret")
    assert client.get("/metrics").status_code == 401
    ok = client.get("/metrics", headers={"Authorization": "Bearer s3cret"})
    assert ok.status_code == 200


def test_recent_requests_window() -> None:
    window = metrics.RecentRequests(max_items=3)
    for i in range(5):
        window.add(metrics.RequestRecord(float(i), "/r", "GET", 200, 1.0))
    assert [r.at for r in window.since(0)] == [2.0, 3.0, 4.0]  # oldest dropped
    assert [r.at for r in window.since(3.5)] == [4.0]
