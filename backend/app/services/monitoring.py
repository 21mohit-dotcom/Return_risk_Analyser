"""Monitoring for the dashboard's "System health" page.

Two questions, two parts:

1. **Is the API healthy?** (`api_health`) Request counts, errors and speed from the
   in-memory window in app/core/metrics.py, plus the last 24 hours of real-time
   scores from Postgres (those survive a restart).

2. **Is the model still seeing the same kind of returns?** (`drift_report`) A model
   learns patterns from past data. If the returns coming in now look different
   (new product mix, a fraud ring, a bug upstream that sends price = 0), its scores
   quietly get worse long before anyone has fraud labels to prove it. Drift
   monitoring compares the inputs and the scores of two periods:
   - reference: the first DRIFT_REFERENCE_DAYS of scored returns (how the world
     looked when the model started work), and
   - current: the latest DRIFT_WINDOW_DAYS.

   The yardstick is the **Population Stability Index (PSI)**: split values into
   bins, compare the share of returns in each bin, and add up
   (current% - reference%) * ln(current% / reference%). Industry rule of thumb,
   used in credit scoring for decades: under 0.1 stable, 0.1 to 0.25 worth
   watching, over 0.25 a real shift (retrain or investigate).

Periods are defined by when the RETURN was requested, not when it was scored, so the
2018 demo data (scored in one batch) still splits into real months.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd
from returnguard_ml.model.dataset import CATEGORICAL_FEATURES, NUMERIC_FEATURES
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import metrics
from app.core.config import settings
from app.ml.scorer import ReturnScorer
from app.schemas.monitoring import (
    ApiHealth,
    DriftReport,
    EndpointStat,
    FeatureDrift,
    MinutePoint,
    Period,
    ScoreBin,
    ScoringStats24h,
)

PSI_WATCH = 0.1
PSI_DRIFT = 0.25
_EPS = 1e-4  # an empty bin would mean ln(0); treat it as "almost empty" instead

FEATURE_LABELS: dict[str, str] = {
    "returns_before": "Earlier returns by the customer",
    "return_ratio": "Share of the customer's items returned",
    "returns_last_30d": "Returns in the last 30 days",
    "returns_last_7d": "Returns in the last 7 days",
    "days_to_return": "Days from delivery to the return request",
    "fast_returns_before": "Earlier returns made within 2 days",
    "avg_days_to_return_before": "Average days to return, earlier returns",
    "is_vague_reason": "Reason text is vague",
    "vague_reasons_before": "Earlier returns with a vague reason",
    "low_rating_returns_before": "Earlier returns after a low rating",
    "suspicious_inspections_before": "Earlier returns that failed inspection",
    "is_high_risk_category": "Item is in a high-risk category",
    "refund_amount": "Refund amount (R$)",
    "orders_last_30d": "Orders in the last 30 days",
    "refund_sum_before": "Money refunded before (R$)",
    "days_since_last_return": "Days since the last return",
    "same_group_returns_before": "Earlier returns in the same category",
    "distinct_groups_returned_before": "Categories returned before",
    "used_inspections_before": "Earlier returns that came back used",
    "mismatch_inspections_before": "Earlier returns with a different item inside",
    "not_received_before": "Earlier returns that never arrived",
    "signup_to_first_order_days": "Days from signup to first order",
    "orders_per_30d": "Orders per month",
    "price": "Item price (R$)",
    "freight_value": "Freight (R$)",
    "freight_share": "Freight share of the refund",
    "items_in_order": "Items in the order",
    "payment_installments": "Payment installments",
    "is_late": "Delivery was late",
    "delivery_days": "Delivery time (days)",
    "days_vs_estimate": "Delivered vs estimate (days)",
    "reason_text_words": "Words in the reason text",
    "product_photos_qty": "Photos on the product page",
    "product_weight_g": "Product weight (g)",
    "reason": "Return reason",
    "category_group": "Product category",
    "payment_type": "Payment method",
}

SCORE_EDGES = list(range(0, 101, 10))


# ---------------------------------------------------------------- API health


def _percentile(values: list[float], q: float) -> float | None:
    return round(float(np.percentile(values, q)), 1) if values else None


def _scoring_last_24h(db: Session) -> ScoringStats24h:
    row = db.execute(
        text(
            """
            SELECT count(*) AS n,
                   count(*) FILTER (WHERE scorer = 'rules') AS rules,
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50,
                   percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95,
                   avg((band = 'high')::int) AS high
            FROM risk_scores
            WHERE source = 'api' AND scored_at >= :since
            """
        ),
        {"since": datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=24)},
    ).one()
    return ScoringStats24h(
        saved_scores=row.n,
        rules_fallback=row.rules,
        p50_ms=round(row.p50, 1) if row.p50 is not None else None,
        p95_ms=round(row.p95, 1) if row.p95 is not None else None,
        high_share=round(float(row.high), 4) if row.high is not None else None,
    )


def _health_findings(
    requests: int, errors: int, error_rate: float, p95: float | None, limited: int, fallback: int
) -> tuple[str, list[str]]:
    """Turn numbers into a status and sentences an analyst can act on."""
    problems: list[str] = []
    warnings: list[str] = []
    if errors:
        sentence = (
            f"{errors} of {requests:,} requests failed with a server error ({error_rate:.1%})."
        )
        (problems if error_rate >= 0.05 else warnings).append(sentence)
    if p95 is not None and p95 > 1000:
        problems.append(f"The API is slow: 95% of requests took up to {p95:,.0f} ms.")
    elif p95 is not None and p95 > 300:
        warnings.append(f"The API is slower than usual: 95% of requests took up to {p95:,.0f} ms.")
    if limited:
        warnings.append(f"{limited:,} requests were refused for coming too fast (rate limit).")
    if fallback:
        warnings.append(
            f"{fallback:,} returns in the last 24 hours were scored by the backup rules, "
            "not the model."
        )
    if requests == 0:
        return "idle", ["No requests in this window yet."]
    status = "problem" if problems else "warning" if warnings else "healthy"
    good = [] if status != "healthy" else ["No server errors, and requests are fast."]
    return status, [*problems, *warnings, *good]


def api_health(db: Session, scorer: ReturnScorer, window_minutes: int = 15) -> ApiHealth:
    now = time.time()
    recent = metrics.RECENT.since(now - window_minutes * 60)
    hour = metrics.RECENT.since(now - 3600)

    durations = [r.duration_ms for r in recent]
    errors = sum(r.status >= 500 for r in recent)
    limited = sum(r.status == 429 for r in recent)
    client = sum(400 <= r.status < 500 and r.status != 429 for r in recent)
    error_rate = errors / len(recent) if recent else 0.0
    p95 = _percentile(durations, 95)

    # Requests per minute for the last hour, oldest first, empty minutes included.
    this_minute = int(now // 60)
    buckets: dict[int, list[metrics.RequestRecord]] = {
        m: [] for m in range(this_minute - 59, this_minute + 1)
    }
    for r in hour:
        minute = int(r.at // 60)
        if minute in buckets:
            buckets[minute].append(r)
    per_minute = [
        MinutePoint(
            minute=datetime.fromtimestamp(m * 60, UTC),
            requests=len(rs),
            errors=sum(r.status >= 500 for r in rs),
            p95_ms=_percentile([r.duration_ms for r in rs], 95),
        )
        for m, rs in buckets.items()
    ]

    by_route: dict[tuple[str, str], list[metrics.RequestRecord]] = {}
    for r in recent:
        by_route.setdefault((r.method, r.route), []).append(r)
    endpoints = sorted(
        (
            EndpointStat(
                method=method,
                route=route,
                requests=len(rs),
                errors=sum(r.status >= 500 for r in rs),
                rate_limited=sum(r.status == 429 for r in rs),
                p95_ms=_percentile([r.duration_ms for r in rs], 95) or 0.0,
            )
            for (method, route), rs in by_route.items()
        ),
        key=lambda e: -e.requests,
    )[:12]

    scoring = _scoring_last_24h(db)
    status, findings = _health_findings(
        len(recent), errors, error_rate, p95, limited, scoring.rules_fallback
    )
    return ApiHealth(
        status=status,
        findings=findings,
        window_minutes=window_minutes,
        process_started_at=datetime.fromtimestamp(metrics.RECENT.started_at, UTC),
        requests=len(recent),
        errors=errors,
        client_errors=client,
        rate_limited=limited,
        error_rate=round(error_rate, 4),
        p50_ms=_percentile(durations, 50),
        p95_ms=p95,
        p99_ms=_percentile(durations, 99),
        per_minute=per_minute,
        endpoints=endpoints,
        scoring=scoring,
        model_version=scorer.version,
        scorer="model" if scorer.model_loaded else "rules",
    )


# ---------------------------------------------------------------- drift


def psi(reference: np.ndarray, current: np.ndarray) -> float:
    """Population Stability Index of two share vectors over the same bins."""
    ref = np.clip(reference, _EPS, None)
    cur = np.clip(current, _EPS, None)
    return float(np.sum((cur - ref) * np.log(cur / ref)))


def psi_status(value: float) -> str:
    return "drift" if value >= PSI_DRIFT else "watch" if value >= PSI_WATCH else "stable"


def _shares(counts: np.ndarray) -> np.ndarray:
    total = counts.sum()
    return counts / total if total else counts.astype(float)


def numeric_psi(ref: pd.Series, cur: pd.Series, bins: int = 10) -> float:
    """Bins are the reference period's deciles, so each holds about 10% of it.
    A feature with few distinct values (0, 1, 2 earlier returns) uses the values."""
    ref, cur = ref.dropna().astype(float), cur.dropna().astype(float)
    if ref.empty or cur.empty:
        return 0.0
    values = np.unique(ref)
    if len(values) <= bins:
        return categorical_psi(ref, cur)
    edges = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)))
    edges[0], edges[-1] = -np.inf, np.inf
    ref_counts = np.histogram(ref, edges)[0]
    cur_counts = np.histogram(cur, edges)[0]
    return psi(_shares(ref_counts), _shares(cur_counts))


def categorical_psi(ref: pd.Series, cur: pd.Series) -> float:
    cats = sorted(set(ref.dropna()) | set(cur.dropna()), key=str)
    ref_counts = ref.value_counts().reindex(cats, fill_value=0).to_numpy()
    cur_counts = cur.value_counts().reindex(cats, fill_value=0).to_numpy()
    return psi(_shares(ref_counts), _shares(cur_counts))


def _typical(values: pd.Series, categorical: bool) -> str:
    values = values.dropna()
    if values.empty:
        return "n/a"
    if categorical:
        top = values.value_counts(normalize=True)
        return f"{top.index[0]} ({top.iloc[0]:.0%})"
    if values.nunique() <= 2 and set(values.unique()) <= {0, 1}:
        return f"{values.mean():.0%} yes"
    return f"median {values.median():,.1f}"


@dataclass
class _Window:
    frame: pd.DataFrame
    start: datetime
    end: datetime


def _load_scores(db: Session) -> pd.DataFrame:
    """The latest score of every scored return, with the return's request time.
    A return can be scored more than once (batch, then again); count it once."""
    rows = db.execute(
        text(
            """
            SELECT DISTINCT ON (s.return_id)
                   s.score, s.band, s.model_version, s.features, r.requested_at
            FROM risk_scores s JOIN returns r ON r.id = s.return_id
            ORDER BY s.return_id, s.scored_at DESC, s.id DESC
            """
        )
    ).all()
    return pd.DataFrame(
        rows, columns=["score", "band", "model_version", "features", "requested_at"]
    )


def _period(w: _Window) -> Period:
    f = w.frame
    return Period(
        start=w.start,
        end=w.end,
        returns=len(f),
        avg_score=round(float(f["score"].mean()), 1) if len(f) else None,
        high_share=round(float((f["band"] == "high").mean()), 4) if len(f) else None,
        model_versions=sorted(f["model_version"].unique().tolist()),
    )


def _empty_report(
    summary: str, notes: list[str], ref: _Window | None = None, cur: _Window | None = None
) -> DriftReport:
    return DriftReport(
        status="not_enough_data",
        summary=summary,
        checked_at=datetime.now(UTC),
        reference=_period(ref) if ref else None,
        current=_period(cur) if cur else None,
        score_psi=None,
        score_status=None,
        score_bins=[],
        features=[],
        notes=notes,
        thresholds={"watch": PSI_WATCH, "drift": PSI_DRIFT},
    )


def compute_drift(
    scores: pd.DataFrame, reference_days: int, window_days: int, min_returns: int
) -> DriftReport:
    if scores.empty:
        return _empty_report(
            "No scored returns yet, so there is nothing to compare.",
            ["Score some returns first (the setup job or the Sandbox page)."],
        )
    scores = scores.sort_values("requested_at")
    first, last = scores["requested_at"].min(), scores["requested_at"].max()
    ref_end = first + timedelta(days=reference_days)
    cur_start = max(last - timedelta(days=window_days), ref_end)
    ref = _Window(scores[scores["requested_at"] < ref_end], first, ref_end)
    # A quiet month may hold too few returns to compare: widen the current period a
    # week at a time (never into the reference period) until it has enough.
    widened = False
    while (scores["requested_at"] >= cur_start).sum() < min_returns and cur_start > ref_end:
        cur_start = max(cur_start - timedelta(days=7), ref_end)
        widened = True
    cur = _Window(scores[scores["requested_at"] >= cur_start], cur_start, last)

    if len(ref.frame) < min_returns or len(cur.frame) < min_returns:
        return _empty_report(
            f"Not enough returns yet: drift needs at least {min_returns} in each period "
            f"(now {len(ref.frame)} and {len(cur.frame)}).",
            [
                f"Reference = the first {reference_days} days of scored returns; current = "
                f"the latest {window_days} days after that."
            ],
            ref if len(ref.frame) else None,
            cur if len(cur.frame) else None,
        )

    # Score distribution, fixed bins of 10 points (also drawn on the dashboard).
    edges = np.array(SCORE_EDGES, dtype=float)
    edges[-1] = 100.0001  # include a score of exactly 100 in the last bin
    ref_bins = _shares(np.histogram(ref.frame["score"], edges)[0])
    cur_bins = _shares(np.histogram(cur.frame["score"], edges)[0])
    score_psi = psi(ref_bins, cur_bins)
    score_bins = [
        ScoreBin(
            label=f"{lo}-{lo + 9 if lo < 90 else 100}",
            reference_share=round(float(r), 4),
            current_share=round(float(c), 4),
        )
        for lo, r, c in zip(SCORE_EDGES[:-1], ref_bins, cur_bins, strict=True)
    ]

    # Input features, from the exact values the scorer saw (risk_scores.features).
    ref_feats = pd.DataFrame(list(ref.frame["features"]))
    cur_feats = pd.DataFrame(list(cur.frame["features"]))
    features: list[FeatureDrift] = []
    for name in [*NUMERIC_FEATURES, *CATEGORICAL_FEATURES]:
        if name not in ref_feats or name not in cur_feats:
            continue
        categorical = name in CATEGORICAL_FEATURES
        value = (
            categorical_psi(ref_feats[name], cur_feats[name])
            if categorical
            else numeric_psi(ref_feats[name], cur_feats[name])
        )
        features.append(
            FeatureDrift(
                name=name,
                label=FEATURE_LABELS.get(name, name),
                psi=round(value, 4),
                status=psi_status(value),
                reference=_typical(ref_feats[name], categorical),
                current=_typical(cur_feats[name], categorical),
            )
        )
    features.sort(key=lambda f: -f.psi)

    worst_feature = features[0] if features else None
    overall = max([score_psi, *(f.psi for f in features)])
    status = psi_status(overall)
    moved = [f for f in features if f.status != "stable"]
    if status == "stable":
        summary = "Stable: new returns look like the ones the model started with."
    elif status == "watch":
        summary = (
            f"Worth watching: {len(moved)} input{'s' if len(moved) != 1 else ''} moved a "
            "little. No action needed yet, check again next week."
        )
    else:
        what = (
            "the scores themselves"
            if score_psi >= PSI_DRIFT
            else f'"{worst_feature.label.lower()}"'
            if worst_feature
            else "the inputs"
        )
        summary = (
            f"Drift: new returns look clearly different from the reference period "
            f"(biggest change: {what}). Check why, and consider retraining."
        )

    notes = [
        f"Reference = returns requested in the first {reference_days} days of scored "
        f"history; current = the latest {window_days} days.",
        "PSI under 0.1 is stable, 0.1 to 0.25 worth watching, above 0.25 drift.",
    ]
    if widened:
        days = (last - cur_start).days
        notes.append(
            f"The latest {window_days} days had fewer than {min_returns} returns, so the "
            f"current period was widened to {days} days."
        )
    versions_ref, versions_cur = set(ref.frame["model_version"]), set(cur.frame["model_version"])
    if versions_ref != versions_cur:
        notes.append(
            "A different model scored part of these periods, so some of the change in "
            "scores comes from the model, not the returns. Input drift is not affected."
        )

    for f in features:
        metrics.DRIFT_PSI.labels(f.name).set(f.psi)
    metrics.DRIFT_PSI.labels("score").set(score_psi)

    return DriftReport(
        status=status,
        summary=summary,
        checked_at=datetime.now(UTC),
        reference=_period(ref),
        current=_period(cur),
        score_psi=round(score_psi, 4),
        score_status=psi_status(score_psi),
        score_bins=score_bins,
        features=features,
        notes=notes,
        thresholds={"watch": PSI_WATCH, "drift": PSI_DRIFT},
    )


_cache: dict[str, Any] = {}
_cache_lock = threading.Lock()
CACHE_SECONDS = 60


def drift_report(db: Session, refresh: bool = False) -> DriftReport:
    """Cached for a minute: the check reads every score, and drift moves over days."""
    with _cache_lock:
        cached = _cache.get("drift")
        if cached and not refresh and time.monotonic() - cached[0] < CACHE_SECONDS:
            report: DriftReport = cached[1]
            return report
    report = compute_drift(
        _load_scores(db),
        settings.drift_reference_days,
        settings.drift_window_days,
        settings.drift_min_returns,
    )
    with _cache_lock:
        _cache["drift"] = (time.monotonic(), report)
    return report
