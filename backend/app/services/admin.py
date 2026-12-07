"""Numbers only admins see: who decided what, and how the scorer is behaving."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ReviewCase, RiskScore, User
from app.schemas.admin import Activity, AnalystActivity, DecisionDay, ScoringStats, VersionCount
from app.services.scoring import utc_now


def activity(db: Session) -> Activity:
    decided = ReviewCase.status == "decided"
    per_user = (
        select(
            User,
            func.count(ReviewCase.id).filter(decided),
            func.count(ReviewCase.id).filter(ReviewCase.decision == "fraud"),
            func.count(ReviewCase.id).filter(ReviewCase.decision == "legit"),
            func.max(ReviewCase.decided_at),
        )
        .outerjoin(ReviewCase, ReviewCase.analyst_id == User.id)
        .group_by(User.id)
        .order_by(func.count(ReviewCase.id).filter(decided).desc(), User.email)
    )
    analysts = [
        AnalystActivity(
            user_id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=u.role,
            is_active=u.is_active,
            decided=n,
            fraud=f,
            legit=lg,
            last_decided_at=last,
        )
        for u, n, f, lg, last in db.execute(per_user).all()
    ]

    day = func.date_trunc("day", ReviewCase.decided_at).label("day")
    since = utc_now() - timedelta(days=30)
    by_day = (
        select(
            day,
            func.count().filter(ReviewCase.decision == "fraud"),
            func.count().filter(ReviewCase.decision == "legit"),
        )
        .where(decided, ReviewCase.decided_at >= since)
        .group_by(day)
        .order_by(day)
    )
    open_cases, oldest = db.execute(
        select(func.count(ReviewCase.id), func.min(ReviewCase.created_at)).where(
            ReviewCase.status == "open"
        )
    ).one()
    return Activity(
        analysts=analysts,
        decisions_by_day=[
            DecisionDay(day=d.date(), fraud=f, legit=lg) for d, f, lg in db.execute(by_day).all()
        ],
        open_cases=open_cases,
        oldest_open_case_at=oldest,
    )


def scoring_stats(db: Session) -> ScoringStats:
    total, api, batch, rules, last = db.execute(
        select(
            func.count(RiskScore.id),
            func.count().filter(RiskScore.source == "api"),
            func.count().filter(RiskScore.source == "batch"),
            func.count().filter(RiskScore.scorer == "rules"),
            func.max(RiskScore.scored_at),
        )
    ).one()
    # percentile_cont is Postgres's exact percentile: p95 = 95% of live scores were faster.
    p50, p95 = db.execute(
        select(
            func.percentile_cont(0.5).within_group(RiskScore.latency_ms),
            func.percentile_cont(0.95).within_group(RiskScore.latency_ms),
        ).where(RiskScore.source == "api", RiskScore.latency_ms.is_not(None))
    ).one()
    versions = db.execute(
        select(
            RiskScore.model_version,
            RiskScore.scorer,
            func.count(),
            func.max(RiskScore.scored_at),
        )
        .group_by(RiskScore.model_version, RiskScore.scorer)
        .order_by(func.max(RiskScore.scored_at).desc())
    ).all()
    return ScoringStats(
        total_scores=total,
        api_scores=api,
        batch_scores=batch,
        rules_scores=rules,
        latency_p50_ms=round(float(p50), 1) if p50 is not None else None,
        latency_p95_ms=round(float(p95), 1) if p95 is not None else None,
        versions=[
            VersionCount(model_version=v, scorer=s, scores=n, last_scored_at=at)
            for v, s, n, at in versions
        ],
        last_scored_at=last,
    )
