"""Score a return: the trained model first, the rule baseline if the model fails.

Why a fallback? A fraud check must never block refunds for everyone because a
model file is missing or a library crashed. The rule scorer is plain Python with
no dependencies, so it is very unlikely to fail. Every response says which scorer
was used (`scorer: "model"` or `"rules"`) so a fallback never goes unnoticed.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from returnguard_ml.model.predict import ReturnRiskModel
from returnguard_ml.scoring.rules import ACTIONS, Rule, RuleScorer, band_for, default_rules

from app.ml.features import rule_context

log = logging.getLogger(__name__)

RULES_VERSION = "rules-v1"
BANDS = ("low", "medium", "high")


@dataclass(frozen=True)
class ScoreResult:
    score: int  # 0 to 100
    fraud_probability: float | None  # calibrated; None when the rules scored it
    band: str
    action: str
    reasons: list[str]
    scorer: str  # "model" or "rules"
    model_version: str


def probability_to_score(p: float, high_cut: float, medium_cut: float) -> int:
    """Map a calibrated probability onto the 0 to 100 score shown to people.

    The bands are fixed for everyone (0 to 40 low, 41 to 70 medium, 71 to 100 high),
    but the model's best hold threshold is a probability chosen in training to cost
    the least money (about 0.20 here, because only ~11% of returns are fraud). So we
    stretch each probability range onto its band, piece by piece:

        p in [0, medium_cut)     -> 0 to 40
        p in [medium_cut, high)  -> 41 to 70
        p in [high_cut, 1]       -> 71 to 100

    The score keeps the order of the probabilities, and "score > 70" means exactly
    "the model's cost-optimal rule says hold". The raw probability is returned too.
    """
    p = min(max(p, 0.0), 1.0)
    if p >= high_cut:
        return round(71 + (p - high_cut) / max(1 - high_cut, 1e-9) * 29)
    if p >= medium_cut:
        return round(41 + (p - medium_cut) / max(high_cut - medium_cut, 1e-9) * 29)
    return min(40, round(p / max(medium_cut, 1e-9) * 40))


def rules_from_rows(rows: list[tuple[str, int, bool]]) -> list[Rule]:
    """Apply the admin's weights and on/off switches (from the `rules` table) to the
    rule conditions defined in code. Rules missing from the table keep their default."""
    settings = {name: (weight, enabled) for name, weight, enabled in rows}
    out: list[Rule] = []
    for rule in default_rules():
        weight, enabled = settings.get(rule.name, (rule.weight, True))
        if enabled:
            out.append(Rule(rule.name, rule.description, weight, rule.condition))
    return out


def file_version(path: Path, metadata: dict[str, Any]) -> str:
    """A short, human-readable model version: family, training date and file hash."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:8]
    family = str(metadata.get("model_family", "model")).lower().replace(" ", "")
    trained = str(metadata.get("trained_at", ""))[:10]
    return f"{family}-{trained}-{digest}"


def file_mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


class ReturnScorer:
    def __init__(self, model: ReturnRiskModel | None, version: str, medium_ratio: float) -> None:
        self.model = model
        self.version = version if model is not None else RULES_VERSION
        self.medium_ratio = medium_ratio
        # Set by from_path: which file this scorer came from and when it last changed,
        # so the API can pick up a model promoted by retraining (see api/deps.py).
        self.source: Path | None = None
        self.source_mtime: float | None = None

    @classmethod
    def from_path(cls, path: Path, medium_ratio: float) -> ReturnScorer:
        """Load the model once at startup. Any problem means: use the rules."""
        mtime = file_mtime(path)
        try:
            model = ReturnRiskModel.load(path)
            version = file_version(path, model.metadata)
        except Exception:
            log.exception("model not loaded; scoring with rules", extra={"path": str(path)})
            scorer = cls(None, RULES_VERSION, medium_ratio)
        else:
            log.info("model loaded", extra={"model_version": version, "threshold": model.threshold})
            scorer = cls(model, version, medium_ratio)
        scorer.source, scorer.source_mtime = path, mtime
        return scorer

    def is_stale(self) -> bool:
        """True when the model file changed since this scorer loaded it."""
        return self.source is not None and file_mtime(self.source) != self.source_mtime

    @property
    def model_loaded(self) -> bool:
        return self.model is not None

    @property
    def family(self) -> str | None:
        """The production model's family (e.g. CatBoost), None when the rules score."""
        if self.model is None:
            return None
        return str(self.model.metadata.get("model_family", "")) or None

    @property
    def threshold(self) -> float | None:
        return self.model.threshold if self.model is not None else None

    def score_frame(
        self, frame: pd.DataFrame, rules: Callable[[], list[Rule]]
    ) -> list[ScoreResult]:
        """Score every row of a feature frame (one row for the API, many for a job).
        `rules` is only called when the fallback is needed (it reads the database)."""
        if self.model is not None:
            try:
                return self._model_scores(self.model, frame)
            except Exception:
                log.exception("model scoring failed; falling back to rules")
        active = rules()
        return [self._rule_score(row, active) for _, row in frame.iterrows()]

    def _model_scores(self, model: ReturnRiskModel, frame: pd.DataFrame) -> list[ScoreResult]:
        decided = model.decide(frame)
        high_cut = model.threshold
        medium_cut = high_cut * self.medium_ratio
        out = []
        for p, reasons in zip(decided["fraud_probability"], decided["reasons"], strict=True):
            score = probability_to_score(float(p), high_cut, medium_cut)
            band = band_for(score)
            out.append(
                ScoreResult(
                    score=score,
                    fraud_probability=round(float(p), 4),
                    band=band,
                    action=ACTIONS[band],
                    reasons=list(reasons),
                    scorer="model",
                    model_version=self.version,
                )
            )
        return out

    def _rule_score(self, row: pd.Series, rules: list[Rule]) -> ScoreResult:
        result = RuleScorer(rules).score(rule_context(row))
        return ScoreResult(
            score=result.score,
            fraud_probability=None,
            band=result.band,
            action=result.action,
            reasons=result.reasons[:3],
            scorer="rules",
            model_version=RULES_VERSION,
        )
