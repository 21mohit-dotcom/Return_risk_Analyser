"""The production model: how it was chosen, and how it keeps learning."""

from typing import Any

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession, Scorer
from app.core.config import settings
from app.schemas.retraining import RetrainingOverview
from app.services.model_report import load_report
from app.services.retraining import overview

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
