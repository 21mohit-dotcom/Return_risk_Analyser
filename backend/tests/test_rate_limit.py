"""Rate limiting: limits per caller, 429 with Retry-After, and no outage when Redis is down."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from limits import parse

from app.core import rate_limit
from app.core.config import settings
from app.core.rate_limit import RateLimiter
from app.core.security import create_access_token


@pytest.fixture
def limited(monkeypatch: pytest.MonkeyPatch) -> RateLimiter:
    """Limits on, small numbers, a fresh in-memory counter for each test."""
    fresh = RateLimiter("memory://")
    monkeypatch.setattr(rate_limit, "limiter", fresh)
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_login", "3/minute")
    monkeypatch.setattr(settings, "rate_limit_default", "5/minute")
    monkeypatch.setattr(settings, "rate_limit_score_user", "2/minute")
    monkeypatch.setattr(settings, "rate_limit_score_service", "4/minute")
    monkeypatch.setattr(settings, "service_api_keys", ["svc-key"])
    return fresh


@pytest.mark.integration
def test_login_is_limited_per_ip(client: TestClient, limited: RateLimiter) -> None:
    form = {"username": "nobody@example.com", "password": "wrong"}
    codes = [client.post("/api/v1/auth/login", data=form).status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]
    r = client.post("/api/v1/auth/login", data=form)
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) >= 1
    assert r.headers["X-RateLimit-Limit"] == "3"
    assert r.headers["X-RateLimit-Remaining"] == "0"
    assert "Too many requests" in r.json()["detail"]


def test_health_is_never_limited(client: TestClient, limited: RateLimiter) -> None:
    for _ in range(20):
        assert client.get("/api/v1/health").status_code == 200


def test_metrics_counts_refused_requests(client: TestClient, limited: RateLimiter) -> None:
    # Not logged in: each call is a 401, and still counts toward the caller's limit.
    codes = [client.get("/api/v1/model/report").status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    body = client.get("/metrics").text
    assert 'returnguard_rate_limited_total{route="/api/v1/model/report"}' in body


def test_caller_keys() -> None:
    from starlette.requests import Request

    def request(headers: dict[str, str]) -> Request:
        raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
        return Request({"type": "http", "headers": raw, "client": ("1.2.3.4", 1)})

    settings_keys = settings.service_api_keys
    try:
        settings.service_api_keys = ["svc-key"]
        assert rate_limit.caller_key(request({"X-API-Key": "svc-key"})).startswith("service:")
        # A wrong key or a forged token must not buy a fresh limit: it counts by IP.
        assert rate_limit.caller_key(request({"X-API-Key": "guess"})) == "ip:1.2.3.4"
        forged = {"Authorization": "Bearer not-a-real-token"}
        assert rate_limit.caller_key(request(forged)) == "ip:1.2.3.4"
        good = {"Authorization": f"Bearer {create_access_token(7, 'analyst')}"}
        assert rate_limit.caller_key(request(good)) == "user:7"
    finally:
        settings.service_api_keys = settings_keys


def test_score_limit_depends_on_caller() -> None:
    assert rate_limit._score("service:abc") == settings.rate_limit_score_service
    assert rate_limit._score("user:1") == settings.rate_limit_score_user
    assert rate_limit._score("ip:1.2.3.4") == settings.rate_limit_score_user


def test_falls_back_to_memory_when_redis_is_down() -> None:
    # Nothing listens on port 1: every Redis call fails at once.
    limiter = RateLimiter("redis://127.0.0.1:1/0")
    item = parse("2/minute")
    results = [limiter.hit(item, "t", "k")[0] for _ in range(3)]
    assert results == [True, True, False]  # still limiting, from memory


@pytest.mark.integration
def test_score_limits_differ_for_service_and_people(api: TestClient, limited: RateLimiter) -> None:
    from tests.conftest import login

    body = {"customer_id": 1, "order_id": "x", "reason": "changed_mind"}
    person = login(api)
    person_codes = [
        api.post("/api/v1/score/return", json=body, headers=person).status_code for _ in range(3)
    ]
    service = {"X-API-Key": "svc-key"}
    service_codes = [
        api.post("/api/v1/score/return", json=body, headers=service).status_code for _ in range(5)
    ]
    assert person_codes[-1] == 429 and 429 not in person_codes[:2]
    assert service_codes[-1] == 429 and 429 not in service_codes[:4]


@pytest.mark.integration
def test_redis_backed_limit_is_shared(seeded_db: object) -> None:
    """Two limiters on the same Redis (two API containers) share one count."""
    a, b = RateLimiter(settings.redis_url), RateLimiter(settings.redis_url)
    a.reset()
    item = parse("3/minute")
    assert [a.hit(item, "shared", "k")[0], b.hit(item, "shared", "k")[0]] == [True, True]
    assert a.hit(item, "shared", "k")[0] is True
    assert b.hit(item, "shared", "k")[0] is False
    a.reset()
