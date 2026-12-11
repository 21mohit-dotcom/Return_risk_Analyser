"""Start the "Retrain live model" GitHub Actions workflow from the dashboard.

On the live site the API cannot retrain by itself: the free server has 512 MB of
memory and a disk that is wiped on every restart. So the dashboard's "Run
retraining" button asks GitHub Actions to run .github/workflows/retrain-live.yml,
which retrains, publishes the model and restarts the API (see docs/deploy.md).

The GitHub token lives only on the server (GITHUB_ACTIONS_TOKEN); the browser
never sees it. Locally, without a token, the feature reports itself as off.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.config import settings
from app.services.errors import ConflictError, ServiceError

log = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"
TIMEOUT_SECONDS = 10

RunMode = Literal["promote", "dry-run"]


class UpstreamError(ServiceError):
    status_code = 502


class RetrainJob(BaseModel):
    id: int
    status: str = Field(description="queued, in_progress or completed")
    conclusion: str | None = Field(description="success, failure, cancelled... once completed")
    started_at: datetime
    url: str = Field(description="The run's page on GitHub, with its full log")
    started_by: str | None


class RetrainJobs(BaseModel):
    enabled: bool = Field(description="False when the server has no GitHub token (local setup)")
    workflow_url: str | None
    running: bool
    jobs: list[RetrainJob] = Field(description="Newest first")


def _call(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    token = settings.github_actions_token
    assert token is not None  # noqa: S101 - callers check enabled() first
    request = urllib.request.Request(  # noqa: S310 - fixed https host
        f"{GITHUB_API}{path}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "returnguard-api",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
            raw = response.read()
    except urllib.error.HTTPError as exc:
        log.warning("github api error", extra={"status": exc.code, "path": path})
        if exc.code in (401, 403, 404):
            raise UpstreamError(
                "GitHub refused the request: check GITHUB_ACTIONS_TOKEN (Actions: read and write)."
            ) from exc
        raise UpstreamError(f"GitHub answered HTTP {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise UpstreamError("Could not reach GitHub. Try again in a minute.") from exc
    return json.loads(raw) if raw else None


def _workflow_path() -> str:
    return f"/repos/{settings.github_repo}/actions/workflows/{settings.retrain_workflow}"


def enabled() -> bool:
    return bool(settings.github_actions_token)


def list_jobs(limit: int = 5) -> RetrainJobs:
    if not enabled():
        return RetrainJobs(enabled=False, workflow_url=None, running=False, jobs=[])
    data = _call("GET", f"{_workflow_path()}/runs?per_page={limit}")
    jobs = [
        RetrainJob(
            id=run["id"],
            status=run["status"],
            conclusion=run.get("conclusion"),
            started_at=run["created_at"],
            url=run["html_url"],
            started_by=(run.get("triggering_actor") or {}).get("login"),
        )
        for run in data.get("workflow_runs", [])
    ]
    return RetrainJobs(
        enabled=True,
        workflow_url=f"https://github.com/{settings.github_repo}/actions/workflows/{settings.retrain_workflow}",
        running=any(job.status != "completed" for job in jobs),
        jobs=jobs,
    )


def start_job(mode: RunMode, new_labels: int, min_new_labels: int, actor: str) -> None:
    """Ask GitHub to run the workflow. One run at a time, and only with enough labels."""
    if not enabled():
        raise ConflictError("Retraining from the dashboard is off: the server has no GitHub token.")
    if new_labels < min_new_labels:
        raise ConflictError(
            f"{new_labels} new analyst reviews; {min_new_labels} are needed for a retraining run."
        )
    if list_jobs(limit=3).running:
        raise ConflictError("A retraining run is already in progress.")
    _call(
        "POST",
        f"{_workflow_path()}/dispatches",
        {"ref": settings.retrain_workflow_ref, "inputs": {"mode": mode, "force": False}},
    )
    log.info("retraining run requested", extra={"mode": mode, "actor": actor})
