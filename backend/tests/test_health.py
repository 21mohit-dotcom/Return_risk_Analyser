"""Tests for the health endpoints.

Unit tests run anywhere. Tests marked `integration` need Postgres and Redis
(`docker compose up -d db redis`); CI starts them as service containers.
Run only the fast ones with:  uv run pytest -m "not integration"
"""

import pytest
from fastapi.testclient import TestClient

from app.api.v1.routes import health


def test_liveness_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_readiness_returns_503_when_redis_is_down(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Pretend both dependencies are down, without needing real services.
    monkeypatch.setattr(health, "_check_redis", lambda: "error")
    monkeypatch.setattr(health, "_check_database", lambda db: "error")

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert (body["status"], body["database"], body["redis"]) == ("error", "error", "error")
    # Readiness also says which scorer is live (the rule fallback is still "ready").
    assert body["scorer"] in {"model", "rules"}


@pytest.mark.integration
def test_readiness_ok_with_real_services(client: TestClient) -> None:
    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["database"], body["redis"]) == ("ok", "ok", "ok")
