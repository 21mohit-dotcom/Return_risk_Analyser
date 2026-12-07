"""How the production model was chosen: the training run's evaluation report."""

from typing import Any

from fastapi import APIRouter

from app.api.deps import CurrentUser
from app.core.config import settings
from app.services.model_report import load_report

router = APIRouter(prefix="/model", tags=["model"])


@router.get("/report", responses={404: {"description": "Training has not written a report"}})
def get_model_report(_: CurrentUser) -> dict[str, Any]:
    """Every model's test results, PR curves, tuning history, threshold costs,
    calibration, SHAP patterns, logistic weights and the class-weight and drift
    experiments, exactly as the last training run measured them."""
    path = settings.report_path or settings.model_path.parent / "evaluation_report.json"
    return load_report(path)
