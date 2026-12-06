"""The trained model as one object: features in, calibrated fraud probability and
reasons out. Phase 3's API loads this file; nothing else from training is needed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from returnguard_ml.model.dataset import encode_categoricals
from returnguard_ml.model.explain import reason_codes
from returnguard_ml.model.metrics import CostModel, expected_value_flags

_EPS = 1e-6


def logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, _EPS, 1 - _EPS)
    return np.asarray(np.log(p / (1 - p)))


class PlattCalibrator:
    """Platt scaling: a 1-feature logistic regression on the model's log-odds.

    Gradient boosting scores rank well but are often over- or under-confident.
    Platt scaling bends them so that "0.3" really means "30% of these are fraud".
    Two parameters, so it is hard to overfit with a few hundred fraud cases
    (isotonic regression is more flexible but needs much more data).
    """

    def __init__(self) -> None:
        self.lr = LogisticRegression(C=1e6)

    def fit(self, p: np.ndarray, y: np.ndarray) -> PlattCalibrator:
        self.lr.fit(logit(p).reshape(-1, 1), y)
        return self

    def predict(self, p: np.ndarray) -> np.ndarray:
        return np.asarray(self.lr.predict_proba(logit(p).reshape(-1, 1))[:, 1])


@dataclass
class ReturnRiskModel:
    booster: Any  # lightgbm.LGBMClassifier
    calibrator: PlattCalibrator
    features: list[str]
    threshold: float
    cost: CostModel
    metadata: dict[str, Any] = field(default_factory=dict)

    def raw_proba(self, frame: pd.DataFrame) -> np.ndarray:
        x = encode_categoricals(frame)[self.features]
        return np.asarray(self.booster.predict_proba(x)[:, 1])

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        """Calibrated probability that each return is fraud."""
        return self.calibrator.predict(self.raw_proba(frame))

    def decide(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Probability, hold/approve decision and the top reasons, per return."""
        x = encode_categoricals(frame)
        p = self.predict_proba(x)
        contrib = np.asarray(self.booster.predict(x[self.features], pred_contrib=True))
        return pd.DataFrame(
            {
                "fraud_probability": p,
                "hold": p >= self.threshold,
                "hold_expected_value": expected_value_flags(
                    p, x["refund_amount"].to_numpy(dtype=float), self.cost
                ),
                "reasons": reason_codes(x, contrib, self.features),
            },
            index=frame.index,
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path)

    @staticmethod
    def load(path: Path) -> ReturnRiskModel:
        model = joblib.load(path)
        if not isinstance(model, ReturnRiskModel):
            raise TypeError(f"{path} does not hold a ReturnRiskModel")
        return model
