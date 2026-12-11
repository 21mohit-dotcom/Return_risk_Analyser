"""The dashboard's "Run retraining" button: starts the GitHub Actions workflow."""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.services import retrain_jobs
from app.services.errors import ConflictError
from tests.conftest import login

RUN = {
    "id": 42,
    "status": "completed",
    "conclusion": "success",
    "created_at": "2026-12-11T11:15:00Z",
    "html_url": "https://github.com/o/r/actions/runs/42",
    "triggering_actor": {"login": "someone"},
}


class FakeGitHub:
    """Stands in for urllib.request.urlopen and records every call."""

    def __init__(self, runs: list[dict[str, Any]]) -> None:
        self.runs = runs
        self.calls: list[tuple[str, str, dict[str, Any] | None]] = []

    def __call__(self, request: urllib.request.Request, timeout: float) -> io.BytesIO:
        body = json.loads(request.data) if request.data else None  # type: ignore[arg-type]
        self.calls.append((request.get_method(), request.full_url, body))
        assert request.get_header("Authorization") == "Bearer test-token"
        if request.get_method() == "POST":
            return io.BytesIO(b"")
        return io.BytesIO(json.dumps({"workflow_runs": self.runs}).encode())


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> FakeGitHub:
    fake = FakeGitHub([RUN])
    monkeypatch.setattr(settings, "github_actions_token", "test-token")
    monkeypatch.setattr("urllib.request.urlopen", fake)
    return fake


def test_off_without_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "github_actions_token", None)
    jobs = retrain_jobs.list_jobs()
    assert (jobs.enabled, jobs.jobs) == (False, [])
    with pytest.raises(ConflictError, match="no GitHub token"):
        retrain_jobs.start_job("promote", 50, 20, "admin@x")


def test_lists_recent_runs(github: FakeGitHub) -> None:
    jobs = retrain_jobs.list_jobs()
    assert jobs.enabled and not jobs.running
    assert jobs.jobs[0].conclusion == "success"
    assert jobs.jobs[0].started_by == "someone"
    method, url, _ = github.calls[0]
    assert method == "GET"
    assert url.endswith("/actions/workflows/retrain-live.yml/runs?per_page=5")


def test_start_dispatches_the_workflow_without_force(github: FakeGitHub) -> None:
    retrain_jobs.start_job("dry-run", 25, 20, "admin@x")
    method, url, body = github.calls[-1]
    assert method == "POST"
    assert url.endswith("/actions/workflows/retrain-live.yml/dispatches")
    assert body == {"ref": "main", "inputs": {"mode": "dry-run", "force": False}}


def test_refuses_with_too_few_reviews(github: FakeGitHub) -> None:
    with pytest.raises(ConflictError, match="19 new analyst reviews"):
        retrain_jobs.start_job("promote", 19, 20, "admin@x")
    assert github.calls == []


def test_one_run_at_a_time(github: FakeGitHub) -> None:
    github.runs = [{**RUN, "status": "in_progress", "conclusion": None}]
    with pytest.raises(ConflictError, match="already in progress"):
        retrain_jobs.start_job("promote", 25, 20, "admin@x")
    assert all(method == "GET" for method, _, _ in github.calls)


def test_bad_token_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(request: urllib.request.Request, timeout: float) -> io.BytesIO:
        raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(settings, "github_actions_token", "bad")
    monkeypatch.setattr("urllib.request.urlopen", refuse)
    with pytest.raises(retrain_jobs.UpstreamError, match="GITHUB_ACTIONS_TOKEN"):
        retrain_jobs.list_jobs()


@pytest.mark.integration
def test_only_admins_can_start_a_run(api: TestClient, github: FakeGitHub) -> None:
    analyst = api.post(
        "/api/v1/model/retraining/jobs", json={"mode": "promote"}, headers=login(api)
    )
    assert analyst.status_code == 403
    # Everyone logged in can see the runs.
    seen = api.get("/api/v1/model/retraining/jobs", headers=login(api))
    assert seen.status_code == 200 and seen.json()["jobs"][0]["id"] == 42


@pytest.mark.integration
def test_admin_start_needs_enough_reviews(api: TestClient, github: FakeGitHub) -> None:
    # The freshly seeded test database has no analyst verdicts yet.
    r = api.post(
        "/api/v1/model/retraining/jobs", json={"mode": "promote"}, headers=login(api, "admin")
    )
    assert r.status_code == 409
    assert "new analyst reviews" in r.json()["detail"]
