"""End-to-end API tests on the fake dataset in Postgres (integration)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from returnguard_ml.scoring.rules import ACTIONS
from sqlalchemy import text

from app.db.session import engine
from app.ml.cache import HistoryCache
from app.ml.scorer import ReturnScorer, ScoreResult
from tests.conftest import API_KEY, login, make_client

pytestmark = pytest.mark.integration

SCORE = "/api/v1/score/return"
KEY = {"X-API-Key": API_KEY}


def free_items(n: int = 1) -> list[tuple[int, str, int, datetime]]:
    """Delivered order items that have not been returned yet."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT o.customer_id, o.id, oi.seq, o.delivered_at FROM orders o "
                "JOIN order_items oi ON oi.order_id = o.id "
                "LEFT JOIN returns r ON r.order_item_id = oi.id "
                "WHERE r.id IS NULL AND o.delivered_at IS NOT NULL "
                "ORDER BY o.customer_id, o.id, oi.seq LIMIT :n"
            ),
            {"n": n},
        ).all()
    return [(r[0], r[1], r[2], r[3]) for r in rows]


def body_for(item: tuple[int, str, int, datetime], **extra: Any) -> dict[str, Any]:
    cid, oid, seq, delivered = item
    return {
        "customer_id": cid,
        "order_id": oid,
        "item_seq": seq,
        "reason": "changed_mind",
        "reason_text": "dont want",
        "requested_at": (delivered + timedelta(days=1)).isoformat(),
        **extra,
    }


class FixedScorer(ReturnScorer):
    """Always answers with the given band: lets a test choose the branch."""

    def __init__(self, band: str, score: int) -> None:
        super().__init__(None, "fixed", 0.5)
        self.result = ScoreResult(
            score, 0.5, band, ACTIONS[band], ["a reason"], "model", "fixed-v1"
        )

    def score_frame(self, frame: Any, rules: Any) -> list[ScoreResult]:
        return [self.result] * len(frame)


# ---------------------------------------------------------------- auth


def test_login_and_me(api: TestClient) -> None:
    headers = login(api)
    me = api.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["role"] == "analyst"


def test_bad_login_and_missing_token(api: TestClient) -> None:
    r = api.post(
        "/api/v1/auth/login",
        data={"username": "analyst@returnguard.dev", "password": "wrong-password"},
    )
    assert r.status_code == 401
    assert api.get("/api/v1/customers").status_code == 401
    bad = {"Authorization": "Bearer not-a-token"}
    assert api.get("/api/v1/customers", headers=bad).status_code == 401


# ---------------------------------------------------------------- scoring


def test_score_with_api_key_saves_everything(api: TestClient) -> None:
    item = free_items()[0]
    r = api.post(SCORE, json=body_for(item), headers=KEY)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["scorer"] == "model" and out["model_version"] == "catboost-test"
    assert 0 <= out["score"] <= 100 and 0 <= out["fraud_probability"] <= 1
    assert out["return_id"] is not None and out["latency_ms"] > 0
    assert r.headers["X-Scored-By"] == "model" and r.headers["X-Request-ID"]

    headers = login(api)
    detail = api.get(f"/api/v1/returns/{out['return_id']}", headers=headers).json()
    assert detail["scores"][0]["score"] == out["score"]
    assert detail["features"]["days_to_return"] == 1
    assert detail["inspection_result"] is None
    # The background task refreshed the customer's summary row.
    customer = api.get(f"/api/v1/customers/{item[0]}", headers=headers).json()
    assert customer["latest_score"] == out["score"]


def test_dry_run_saves_nothing(api: TestClient) -> None:
    item = free_items()[0]
    r = api.post(f"{SCORE}?dry_run=true", json=body_for(item), headers=login(api))
    assert r.status_code == 200 and r.json()["dry_run"] and r.json()["return_id"] is None
    assert free_items()[0] == item  # still not returned


def test_idempotency_key_replays_the_first_answer(api: TestClient) -> None:
    item = free_items()[0]
    headers = {**KEY, "Idempotency-Key": "retry-123"}
    first = api.post(SCORE, json=body_for(item), headers=headers)
    second = api.post(SCORE, json=body_for(item), headers=headers)
    assert first.status_code == second.status_code == 200
    assert second.headers["Idempotent-Replayed"] == "true"
    assert first.json()["return_id"] == second.json()["return_id"]
    # Without the key, the same item is a conflict (already returned).
    third = api.post(SCORE, json=body_for(item), headers=KEY)
    assert third.status_code == 409


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"order_id": "no-such-order"}, 404),
        ({"customer_id": 999_999}, 422),
        ({"requested_at": "2000-01-01T00:00:00"}, 422),
        ({"refund_amount": 1_000_000}, 422),
        ({"reason": "because"}, 422),
    ],
)
def test_invalid_requests(api: TestClient, change: dict[str, Any], status: int) -> None:
    item = free_items()[0]
    r = api.post(SCORE, json={**body_for(item), **change}, headers=KEY)
    assert r.status_code == status, r.text


def test_scoring_needs_a_key_or_a_login(api: TestClient) -> None:
    item = free_items()[0]
    assert api.post(SCORE, json=body_for(item)).status_code == 401
    assert api.post(SCORE, json=body_for(item), headers={"X-API-Key": "nope"}).status_code == 401


def test_rule_fallback_when_no_model(seeded_db: Any, fake_cache: HistoryCache) -> None:
    with make_client(ReturnScorer(None, "", 0.5), fake_cache) as client:
        item = free_items()[0]
        r = client.post(SCORE, json=body_for(item), headers=login(client))
        assert r.status_code == 200
        assert r.json()["scorer"] == "rules" and r.json()["fraud_probability"] is None


def test_history_is_cached_then_invalidated(api: TestClient, fake_cache: HistoryCache) -> None:
    a, b = free_items(2)
    if a[0] != b[0]:
        pytest.skip("needs two free items of one customer")
    api.post(f"{SCORE}?dry_run=true", json=body_for(a), headers=KEY)
    assert fake_cache.get(a[0]) is not None  # cached by the dry run
    api.post(SCORE, json=body_for(a), headers=KEY)
    assert fake_cache.get(a[0]) is None  # new return saved -> cache dropped


# ---------------------------------------------------------------- review loop


def test_high_risk_return_goes_through_review(seeded_db: Any, fake_cache: HistoryCache) -> None:
    with make_client(FixedScorer("high", 90), fake_cache) as client:
        item = free_items()[0]
        scored = client.post(SCORE, json=body_for(item), headers=login(client)).json()
        case_id = scored["review_case_id"]
        assert case_id is not None

        analyst = login(client)
        queue = client.get("/api/v1/review-queue", headers=analyst).json()
        assert case_id in [c["id"] for c in queue["items"]]
        assert (
            client.get(f"/api/v1/returns/{scored['return_id']}", headers=analyst).json()["status"]
            == "on_hold"
        )

        decided = client.post(
            f"/api/v1/review-cases/{case_id}/decision",
            json={"decision": "fraud", "notes": "same pattern as last month"},
            headers=analyst,
        )
        assert decided.status_code == 200 and decided.json()["status"] == "decided"
        again = client.post(
            f"/api/v1/review-cases/{case_id}/decision", json={"decision": "legit"}, headers=analyst
        )
        assert again.status_code == 409

        ret = client.get(f"/api/v1/returns/{scored['return_id']}", headers=analyst).json()
        assert ret["status"] == "rejected" and ret["review_decision"] == "fraud"
        labels = client.get("/api/v1/review-cases/labels", headers=analyst).json()
        assert {"return_id": scored["return_id"], "is_fraud": True} | {
            k: labels[-1][k] for k in ("model_version", "score", "decided_at")
        } in labels
        customer = client.get(f"/api/v1/customers/{item[0]}", headers=analyst).json()
        assert customer["confirmed_fraud_cases"] >= 1
        summary = client.get("/api/v1/analytics/summary", headers=analyst).json()
        assert summary["confirmed_fraud"] >= 1 and summary["review_precision"] is not None
        assert client.get("/api/v1/review-cases/999999", headers=analyst).status_code == 404


def test_low_risk_return_is_approved_without_a_case(
    seeded_db: Any, fake_cache: HistoryCache
) -> None:
    with make_client(FixedScorer("low", 5), fake_cache) as client:
        item = free_items()[0]
        out = client.post(SCORE, json=body_for(item), headers=login(client)).json()
        assert out["review_case_id"] is None
        ret = client.get(f"/api/v1/returns/{out['return_id']}", headers=login(client)).json()
        assert ret["status"] == "approved"


# ---------------------------------------------------------------- lookups


def test_customer_list_filters_sort_and_pages(api: TestClient) -> None:
    headers = login(api)
    page = api.get("/api/v1/customers?size=5&sort=-return_ratio", headers=headers).json()
    ratios = [c["return_ratio"] for c in page["items"]]
    assert ratios == sorted(ratios, reverse=True) and page["total"] >= len(ratios)
    fashion = api.get(
        "/api/v1/customers?category=fashion&min_ratio=0.1&min_returns=1", headers=headers
    ).json()
    assert all(c["return_ratio"] >= 0.1 for c in fashion["items"])
    found = api.get("/api/v1/customers?q=customer 1", headers=headers).json()
    assert found["total"] >= 1
    assert api.get("/api/v1/customers?size=1000", headers=headers).status_code == 422
    assert api.get("/api/v1/customers/999999", headers=headers).status_code == 404


def test_customer_detail_and_returns_list(api: TestClient) -> None:
    headers = login(api)
    detail = api.get("/api/v1/customers/5", headers=headers).json()
    assert detail["returns_count"] == len(detail["returns"]) > 0
    assert set(detail["flags"]) >= {"failed_inspections", "high_risk_returns"}
    listed = api.get("/api/v1/returns?customer_id=5&size=2", headers=headers).json()
    assert listed["total"] == detail["returns_count"] and len(listed["items"]) <= 2
    assert api.get("/api/v1/returns?status=closed&band=low", headers=headers).status_code == 200
    assert api.get("/api/v1/returns/999999", headers=headers).status_code == 404


def test_analytics(api: TestClient) -> None:
    headers = login(api)
    api.post(SCORE, json=body_for(free_items()[0]), headers=KEY)
    summary = api.get("/api/v1/analytics/summary", headers=headers).json()
    assert summary["total_returns"] > 0 and summary["scored_returns"] >= 1
    trend = api.get("/api/v1/analytics/trends?granularity=month", headers=headers).json()
    assert sum(p["returns"] for p in trend) == summary["total_returns"]
    window = api.get(
        "/api/v1/analytics/trends?granularity=week&start=2017-06-01&end=2017-09-01",
        headers=headers,
    ).json()
    assert all("2017-05-29" <= p["period"] < "2017-09-01" for p in window)
    cats = api.get("/api/v1/analytics/categories", headers=headers).json()
    assert sum(c["returns"] for c in cats) == summary["total_returns"]


def test_flagged_csv_export(seeded_db: Any, fake_cache: HistoryCache) -> None:
    with make_client(FixedScorer("high", 88), fake_cache) as client:
        headers = login(client)
        item = free_items()[0]
        client.post(SCORE, json=body_for(item), headers=headers)
        r = client.get("/api/v1/export/flagged.csv", headers=headers)
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
        lines = r.text.strip().splitlines()
        assert lines[0].startswith("id,name,email") and any(
            line.startswith(f"{item[0]},") for line in lines[1:]
        )


# ---------------------------------------------------------------- rules (admin)


def test_rules_admin_only_and_used_by_fallback(seeded_db: Any, fake_cache: HistoryCache) -> None:
    with make_client(ReturnScorer(None, "", 0.5), fake_cache) as client:
        analyst, admin = login(client), login(client, "admin")
        rules = client.get("/api/v1/rules", headers=analyst).json()
        vague = next(r for r in rules if r["name"] == "vague_reason")
        url = f"/api/v1/rules/{vague['id']}"
        assert client.put(url, json={"enabled": False}, headers=analyst).status_code == 403
        assert client.put("/api/v1/rules/999", json={}, headers=admin).status_code == 404
        r = client.put(url, json={"enabled": False, "weight": 12}, headers=admin)
        assert r.status_code == 200 and r.json() == {**vague, "enabled": False, "weight": 12}

        out = client.post(
            f"{SCORE}?dry_run=true", json=body_for(free_items()[0]), headers=analyst
        ).json()
        assert "Reason text is vague or empty" not in out["reasons"]


def test_migration_rules_match_code_defaults(seeded_db: Any) -> None:
    from returnguard_ml.scoring.rules import default_rules

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE rules SET weight = 10, enabled = true WHERE name = 'vague_reason'")
        )
        rows = conn.execute(text("SELECT name, description, weight FROM rules ORDER BY id")).all()
    assert [tuple(r) for r in rows] == [(r.name, r.description, r.weight) for r in default_rules()]


# ---------------------------------------------------------------- batch job


def test_batch_job_scores_and_opens_cases(
    seeded_db: Any, model_scorer: ReturnScorer, fake_cache: HistoryCache
) -> None:
    from app.db.session import SessionLocal
    from app.jobs.score_returns import score_since

    with SessionLocal() as db:
        counts = score_since(db, model_scorer, datetime(2017, 1, 1), replace=False)
        assert counts["scored"] > 50 and counts["rules_fallback"] == 0
        again = score_since(db, model_scorer, datetime(2017, 1, 1), replace=False)
        assert again["scored"] == 0  # already scored: nothing to do
        redo = score_since(db, model_scorer, datetime(2017, 1, 1), replace=True)
        assert redo["scored"] == counts["scored"] and redo["high"] == counts["high"]

    with make_client(model_scorer, fake_cache) as client:
        headers = login(client)
        queue = client.get("/api/v1/review-queue?size=100&status=all", headers=headers).json()
        assert queue["total"] == counts["high"]
        scores = [c["score"] for c in queue["items"]]
        assert scores == sorted(scores, reverse=True) and all(s > 70 for s in scores)
        listed = client.get("/api/v1/customers?band=high&sort=-score", headers=headers).json()
        assert listed["total"] >= 1
