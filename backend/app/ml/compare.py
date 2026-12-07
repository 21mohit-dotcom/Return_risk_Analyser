"""Side-by-side opinions from every model the training race produced.

Training saves each finished model (logistic regression, Random Forest, LightGBM,
XGBoost, CatBoost) to models/compare/. They are loaded on the first comparison
request, not at startup, because most API calls never need them. Only the
production model (models/returnguard_model.joblib) ever decides a return.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

import pandas as pd
from returnguard_ml.model.predict import ReturnRiskModel
from returnguard_ml.scoring.rules import Rule, RuleScorer, band_for

from app.ml.features import rule_context
from app.ml.scorer import probability_to_score
from app.schemas.compare import ModelOpinion

log = logging.getLogger(__name__)

RULES_NAME = "Rule baseline"


class ModelComparison:
    def __init__(self, directory: Path, medium_ratio: float) -> None:
        self.directory = directory
        self.medium_ratio = medium_ratio
        self._models: dict[str, ReturnRiskModel] | None = None
        self._lock = threading.Lock()

    def models(self) -> dict[str, ReturnRiskModel]:
        with self._lock:
            if self._models is None:
                self._models = {}
                for path in sorted(self.directory.glob("*.joblib")):
                    try:
                        model = ReturnRiskModel.load(path)
                    except Exception:
                        log.exception("comparison model not loaded", extra={"path": str(path)})
                        continue
                    name = str(model.metadata.get("model_family", path.stem))
                    self._models[name] = model
                log.info("comparison models loaded", extra={"models": list(self._models)})
            return self._models

    def opinions(self, frame: pd.DataFrame, production_family: str | None) -> list[ModelOpinion]:
        """Every saved model's view of the first row of `frame` (model features)."""
        out = []
        for name, model in self.models().items():
            p = float(model.predict_proba(frame)[0])
            score = probability_to_score(p, model.threshold, model.threshold * self.medium_ratio)
            test_auc = model.metadata.get("test_pr_auc")
            out.append(
                ModelOpinion(
                    model=name,
                    fraud_probability=round(p, 4),
                    score=score,
                    band=band_for(score),
                    would_hold=p >= model.threshold,
                    threshold=round(model.threshold, 4),
                    test_pr_auc=round(float(test_auc), 4) if test_auc is not None else None,
                    is_production=name == production_family,
                )
            )
        return out


def rule_opinion(row: pd.Series, rules: list[Rule]) -> ModelOpinion:
    """The rule baseline on the same row (needs the full feature row, with history)."""
    result = RuleScorer(rules).score(rule_context(row))
    return ModelOpinion(
        model=RULES_NAME,
        fraud_probability=None,
        score=result.score,
        band=result.band,
        would_hold=result.band == "high",
        threshold=None,
        test_pr_auc=0.36,  # docs/results/rule_baseline.md
        is_production=False,
    )


def ordered(opinions: list[ModelOpinion]) -> list[ModelOpinion]:
    return sorted(opinions, key=lambda o: (not o.is_production, -o.score, o.model))
