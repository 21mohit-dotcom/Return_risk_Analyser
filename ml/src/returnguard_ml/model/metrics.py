"""How we judge a fraud model: ranking quality, calibration, and money.

PR-AUC says how well the model ranks fraud above honest returns. It does not say
where to draw the line. The line is a business decision, so we price each outcome
and pick the threshold that loses the least money on the validation months.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from returnguard_ml.evaluate_rules import recall_at_precision


@dataclass(frozen=True)
class CostModel:
    """What each decision costs, in R$. Assumptions: change them and re-run.

    - Approve a fraud return: we lose the refund.
    - Hold any return for review: an analyst spends about 5 minutes on it.
    - Hold an honest return: the customer waits and some never buy again.
    """

    review_cost: float = 8.0
    honest_friction_cost: float = 20.0

    def as_dict(self) -> dict[str, float]:
        return asdict(self)


def decision_cost(
    y: np.ndarray, refund: np.ndarray, flagged: np.ndarray, cost: CostModel
) -> dict[str, float]:
    """Total R$ cost of a set of hold (flagged) / approve decisions."""
    y, flagged = y.astype(bool), flagged.astype(bool)
    missed = float(refund[y & ~flagged].sum())
    reviews = float(flagged.sum() * cost.review_cost)
    friction = float((flagged & ~y).sum() * cost.honest_friction_cost)
    return {
        "total_cost": missed + reviews + friction,
        "fraud_refunds_lost": missed,
        "fraud_refunds_saved": float(refund[y & flagged].sum()),
        "review_cost": reviews,
        "friction_cost": friction,
        "flagged": float(flagged.sum()),
        "flag_rate": float(flagged.mean()) if flagged.size else 0.0,
        "precision": float(y[flagged].mean()) if flagged.any() else 0.0,
        "recall": float(flagged[y].mean()) if y.any() else 0.0,
    }


def best_threshold(
    y: np.ndarray, p: np.ndarray, refund: np.ndarray, cost: CostModel
) -> tuple[float, float]:
    """The probability cut-off with the lowest total cost. Returns (threshold, cost)."""
    candidates = np.unique(np.concatenate([np.round(p, 4), [1.01]]))
    costs = [decision_cost(y, refund, p >= t, cost)["total_cost"] for t in candidates]
    i = int(np.argmin(costs))
    return float(candidates[i]), float(costs[i])


def expected_value_flags(p: np.ndarray, refund: np.ndarray, cost: CostModel) -> np.ndarray:
    """Hold a return when its expected loss beats the expected cost of holding it.

    p * refund  >  review_cost + (1 - p) * honest_friction_cost

    Only valid if p is a real probability, which is why we calibrate.
    """
    return np.asarray(p * refund > cost.review_cost + (1 - p) * cost.honest_friction_cost)


def expected_calibration_error(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    """Average gap between predicted and actual fraud rate, over equal-width bins."""
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    ece = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            ece += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(ece)


def ranking_metrics(y: np.ndarray, p: np.ndarray) -> dict[str, float]:
    top_n = max(1, int(len(y) * 0.05))
    order = np.argsort(-p, kind="stable")
    both = y.min() != y.max()
    return {
        "pr_auc": float(average_precision_score(y, p)) if both else float("nan"),
        "roc_auc": float(roc_auc_score(y, p)) if both else float("nan"),
        "recall_at_80_precision": recall_at_precision(y, p, 0.8) if both else float("nan"),
        "precision_top_5pct": float(y[order[:top_n]].mean()),
    }


def probability_metrics(y: np.ndarray, p: np.ndarray) -> dict[str, float]:
    return {
        "brier": float(brier_score_loss(y, p)),
        "ece": expected_calibration_error(y, p),
        "mean_predicted": float(p.mean()),
        "actual_rate": float(y.mean()),
    }


def bootstrap_pr_auc_ci(
    y: np.ndarray, p: np.ndarray, n: int = 300, seed: int = 0
) -> tuple[float, float]:
    """95% interval for PR-AUC by resampling the test returns with replacement.

    With a few hundred fraud cases, a 0.02 gap between two models can be luck.
    """
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if y[i].min() != y[i].max():
            values.append(average_precision_score(y[i], p[i]))
    if not values:
        return float("nan"), float("nan")
    lo, hi = np.percentile(values, [2.5, 97.5])
    return float(lo), float(hi)
