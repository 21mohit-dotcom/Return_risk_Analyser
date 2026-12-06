"""Rule-based return risk scorer: the baseline every model must beat.

Each rule adds points when it fires; the total (capped at 100) is the risk score.
It is deliberately plain Python with no pandas, so the API (Phase 3) can use it as
a fallback when the ML model is unavailable, and an admin can edit the weights.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

LOW_MAX = 40
MEDIUM_MAX = 70


@dataclass(frozen=True)
class ReturnContext:
    """Everything known when a return is requested (history is before that moment)."""

    orders_before: int
    returns_before: int
    vague_reasons_before: int
    fast_returns_before: int
    low_rating_returns_before: int
    suspicious_inspections_before: int
    account_age_days: int
    days_to_return: int
    refund_amount: float
    is_vague_reason: bool
    is_high_risk_category: bool

    @property
    def return_ratio(self) -> float:
        return self.returns_before / self.orders_before if self.orders_before else 0.0


@dataclass(frozen=True)
class Rule:
    name: str
    description: str
    weight: int
    condition: Callable[[ReturnContext], bool]


def default_rules() -> list[Rule]:
    return [
        Rule(
            "high_return_ratio",
            "Returned at least half of past orders (3+ orders)",
            25,
            lambda c: c.orders_before >= 3 and c.return_ratio >= 0.5,
        ),
        Rule(
            "past_suspicious_inspection",
            "A past return failed warehouse inspection (used, swapped or never arrived)",
            30,
            lambda c: c.suspicious_inspections_before >= 1,
        ),
        Rule(
            "very_fast_return",
            "Return requested within 2 days of delivery",
            15,
            lambda c: c.days_to_return <= 2,
        ),
        Rule(
            "repeat_fast_returner",
            "2+ past returns made within 2 days of delivery",
            10,
            lambda c: c.fast_returns_before >= 2,
        ),
        Rule(
            "vague_reason",
            "Reason text is vague or empty",
            10,
            lambda c: c.is_vague_reason,
        ),
        Rule(
            "repeat_vague_reasons",
            "2+ past returns with vague reasons",
            10,
            lambda c: c.vague_reasons_before >= 2,
        ),
        Rule(
            "high_risk_category",
            "Fashion or electronics item",
            10,
            lambda c: c.is_high_risk_category,
        ),
        Rule(
            "new_account",
            "Account younger than 30 days",
            10,
            lambda c: c.account_age_days < 30,
        ),
        Rule(
            "high_refund",
            "Refund above R$ 500",
            10,
            lambda c: c.refund_amount > 500,
        ),
        Rule(
            "low_rating_returner",
            "2+ past returns on orders the customer rated 1 or 2 stars",
            5,
            lambda c: c.low_rating_returns_before >= 2,
        ),
    ]


def band_for(score: int) -> str:
    if score <= LOW_MAX:
        return "low"
    if score <= MEDIUM_MAX:
        return "medium"
    return "high"


ACTIONS = {
    "low": "auto_approve",
    "medium": "refund_after_inspection",
    "high": "hold_for_review",
}


@dataclass(frozen=True)
class RuleResult:
    score: int
    band: str
    action: str
    reasons: list[str] = field(default_factory=list)


class RuleScorer:
    def __init__(self, rules: list[Rule] | None = None) -> None:
        self.rules = rules if rules is not None else default_rules()

    def score(self, ctx: ReturnContext) -> RuleResult:
        fired = [r for r in self.rules if r.condition(ctx)]
        fired.sort(key=lambda r: r.weight, reverse=True)
        total = min(100, sum(r.weight for r in fired))
        band = band_for(total)
        return RuleResult(total, band, ACTIONS[band], [r.description for r in fired])
