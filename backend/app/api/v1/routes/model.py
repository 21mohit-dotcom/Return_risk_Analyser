"""The production model: how it was chosen, and how it keeps learning."""

from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel

from app.api.deps import AdminUser, CurrentUser, DbSession, Scorer
from app.core.config import settings
from app.schemas.retraining import RetrainingOverview
from app.services import retrain_jobs
from app.services.model_report import load_report
from app.services.retrain_jobs import RetrainJobs, RunMode
from app.services.retraining import (
    feedback_labels,
    labels_through,
    load_runs,
    overview,
    policy,
    runs_path,
)

router = APIRouter(prefix="/model", tags=["model"])


@router.get("/report", responses={404: {"description": "Training has not written a report"}})
def get_model_report(_: CurrentUser) -> dict[str, Any]:
    """Every model's test results, PR curves, tuning history, threshold costs,
    calibration, SHAP patterns, logistic weights and the class-weight and drift
    experiments, exactly as the last training run measured them."""
    path = settings.report_path or settings.model_path.parent / "evaluation_report.json"
    return load_report(path)


@router.get("/retraining")
def get_retraining(db: DbSession, _: CurrentUser, scorer: Scorer) -> RetrainingOverview:
    """The feedback loop: analyst verdicts available as labels, the live model, the
    promotion policy, and every retraining run (champion vs challenger on the
    holdout, and whether the challenger was promoted)."""
    return overview(db, scorer)


class RetrainJobRequest(BaseModel):
    mode: RunMode = "promote"


@router.get("/retraining/jobs")
def get_retraining_jobs(_: CurrentUser) -> RetrainJobs:
    """Recent runs of the "Retrain live model" GitHub Actions workflow (live site only)."""
    return retrain_jobs.list_jobs()


@router.post(
    "/retraining/jobs",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        403: {"description": "Admins only"},
        409: {"description": "Off, a run is in progress, or too few new reviews"},
        502: {"description": "GitHub refused or could not be reached"},
    },
)
def start_retraining_job(body: RetrainJobRequest, db: DbSession, user: AdminUser) -> RetrainJobs:
    """Start a retraining run on GitHub Actions: retrain with the analyst reviews,
    promote only if not worse ("promote") or only compare ("dry-run"), then restart
    the API with the result. The run takes about 10 minutes."""
    labels = feedback_labels(db, labels_through(load_runs(runs_path())))
    retrain_jobs.start_job(body.mode, labels.since_last_run, policy().min_new_labels, user.email)
    return retrain_jobs.list_jobs()
