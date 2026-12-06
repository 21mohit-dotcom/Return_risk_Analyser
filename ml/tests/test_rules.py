from dataclasses import replace

import pytest

from returnguard_ml.scoring.rules import ReturnContext, RuleScorer, band_for

CLEAN = ReturnContext(
    orders_before=10,
    returns_before=1,
    vague_reasons_before=0,
    fast_returns_before=0,
    low_rating_returns_before=0,
    suspicious_inspections_before=0,
    account_age_days=400,
    days_to_return=10,
    refund_amount=80.0,
    is_vague_reason=False,
    is_high_risk_category=False,
)


EDGES = [(0, "low"), (40, "low"), (41, "medium"), (70, "medium"), (71, "high"), (100, "high")]


@pytest.mark.parametrize(("score", "band"), EDGES)
def test_band_edges(score: int, band: str) -> None:
    assert band_for(score) == band


def test_clean_customer_scores_zero() -> None:
    result = RuleScorer().score(CLEAN)
    assert result.score == 0
    assert result.band == "low"
    assert result.action == "auto_approve"
    assert result.reasons == []


def test_each_rule_adds_its_weight() -> None:
    result = RuleScorer().score(replace(CLEAN, days_to_return=1, is_vague_reason=True))
    assert result.score == 25
    assert result.reasons[0] == "Return requested within 2 days of delivery"


def test_return_ratio_needs_three_orders() -> None:
    scorer = RuleScorer()
    assert scorer.score(replace(CLEAN, orders_before=2, returns_before=2)).score == 0
    assert scorer.score(replace(CLEAN, orders_before=4, returns_before=2)).score == 25


def test_wardrobing_profile_is_high_risk() -> None:
    ctx = replace(
        CLEAN,
        orders_before=4,
        returns_before=3,
        fast_returns_before=2,
        suspicious_inspections_before=1,
        days_to_return=1,
        is_high_risk_category=True,
    )
    result = RuleScorer().score(ctx)
    assert result.band == "high"
    assert result.action == "hold_for_review"


def test_score_is_capped_at_100() -> None:
    ctx = ReturnContext(
        orders_before=3,
        returns_before=3,
        vague_reasons_before=5,
        fast_returns_before=5,
        low_rating_returns_before=5,
        suspicious_inspections_before=5,
        account_age_days=1,
        days_to_return=1,
        refund_amount=2000.0,
        is_vague_reason=True,
        is_high_risk_category=True,
    )
    assert RuleScorer().score(ctx).score == 100


def test_custom_rules_replace_defaults() -> None:
    assert RuleScorer(rules=[]).score(replace(CLEAN, days_to_return=1)).score == 0
