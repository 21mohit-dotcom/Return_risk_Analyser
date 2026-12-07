"""POST /score/return, step by step (the "real-time scoring path").

1. Replay: if this Idempotency-Key was seen before, return the first answer.
2. Check the request against the database: the order item exists, belongs to the
   customer, was delivered, and has not been returned already.
3. Read the customer's history from Redis, or from Postgres on a cache miss.
4. Build the model features with the training code (app/ml/features.py).
5. Score: the model, or the rule fallback if the model is missing or fails.
6. Save the return, its score and, when the band is high, a review case.
7. Forget the cached history (it now has a new return) and answer.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ml.cache import HistoryCache
from app.ml.compare import ModelComparison, ordered, rule_opinion
from app.ml.features import NewReturn, build_features, feature_snapshot
from app.ml.history import History, load_history
from app.ml.scorer import ReturnScorer, ScoreResult
from app.models import Order, OrderItem, Product, Return, ReviewCase, RiskScore
from app.schemas.compare import Comparison
from app.schemas.score import ScoreRequest, ScoreResponse
from app.services.errors import ConflictError, InvalidRequestError, NotFoundError
from app.services.rules import active_rules

log = logging.getLogger(__name__)

# What happens to the return itself, per band.
RETURN_STATUS = {"low": "approved", "medium": "awaiting_inspection", "high": "on_hold"}


@dataclass
class ScoreOutcome:
    response: ScoreResponse
    replayed: bool = False  # True when an Idempotency-Key matched an earlier request


def utc_now() -> datetime:
    """Naive UTC, matching the TIMESTAMP WITHOUT TIME ZONE columns of the data."""
    return datetime.now(UTC).replace(tzinfo=None)


def _naive_utc(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


def get_history(db: Session, cache: HistoryCache, customer_id: int) -> History:
    history = cache.get(customer_id)
    if history is None:
        history = load_history(db.connection(), customer_id)
        cache.set(customer_id, history)
    return history


def response_from_row(score: RiskScore, case_id: int | None, *, latency_ms: float) -> ScoreResponse:
    return ScoreResponse(
        return_id=score.return_id,
        customer_id=score.customer_id,
        score=score.score,
        fraud_probability=score.fraud_probability,
        band=score.band,
        action=score.action,
        reasons=list(score.top_reasons),
        scorer=score.scorer,
        model_version=score.model_version,
        review_case_id=case_id,
        scored_at=score.scored_at,
        latency_ms=latency_ms,
    )


def _replay(db: Session, key: str) -> ScoreOutcome | None:
    score = db.scalar(select(RiskScore).where(RiskScore.idempotency_key == key))
    if score is None:
        return None
    case_id = db.scalar(select(ReviewCase.id).where(ReviewCase.risk_score_id == score.id))
    latency = score.latency_ms or 0.0
    return ScoreOutcome(response_from_row(score, case_id, latency_ms=latency), replayed=True)


def _new_return(db: Session, req: ScoreRequest) -> tuple[NewReturn, int]:
    """Validate the request against the database; describe the new return and give
    the order item's id."""
    row = db.execute(
        select(OrderItem, Order, Product)
        .join(Order, Order.id == OrderItem.order_id)
        .join(Product, Product.id == OrderItem.product_id)
        .where(OrderItem.order_id == req.order_id, OrderItem.seq == req.item_seq)
    ).one_or_none()
    if row is None:
        raise NotFoundError(f"Order {req.order_id} has no item {req.item_seq}.")
    item, order, product = row
    if order.customer_id != req.customer_id:
        raise InvalidRequestError("This order belongs to a different customer.")
    if order.delivered_at is None:
        raise InvalidRequestError("Only delivered orders can be returned.")
    existing = db.scalar(select(Return.id).where(Return.order_item_id == item.id))
    if existing is not None:
        raise ConflictError(f"This item was already returned (return {existing}).")

    requested_at = _naive_utc(req.requested_at) if req.requested_at else utc_now()
    if requested_at < order.delivered_at:
        raise InvalidRequestError("A return cannot be requested before the item was delivered.")
    paid = float(item.price + item.freight_value)
    refund = req.refund_amount if req.refund_amount is not None else paid
    if refund > paid + 0.005:
        raise InvalidRequestError(f"Refund R$ {refund:.2f} is more than the R$ {paid:.2f} paid.")
    new = NewReturn(
        customer_id=req.customer_id,
        order_id=order.id,
        item_seq=item.seq,
        product_id=product.id,
        category_group=product.category_group,
        requested_at=requested_at,
        days_to_return=(requested_at - order.delivered_at).days,
        reason=req.reason,
        reason_text=req.reason_text.strip(),
        refund_amount=round(refund, 2),
    )
    return new, item.id


def _save(
    db: Session,
    new: NewReturn,
    item_id: int,
    result: ScoreResult,
    features: dict[str, object],
    idempotency_key: str | None,
    latency_ms: float,
) -> tuple[RiskScore, ReviewCase | None]:
    ret = Return(
        order_item_id=item_id,
        customer_id=new.customer_id,
        requested_at=new.requested_at,
        days_to_return=new.days_to_return,
        reason=new.reason,
        reason_text=new.reason_text,
        refund_amount=Decimal(str(new.refund_amount)),
        status=RETURN_STATUS[result.band],
    )
    db.add(ret)
    db.flush()  # sends the INSERT now so ret.id is known
    score = RiskScore(
        return_id=ret.id,
        customer_id=new.customer_id,
        score=result.score,
        fraud_probability=result.fraud_probability,
        band=result.band,
        action=result.action,
        scorer=result.scorer,
        model_version=result.model_version,
        top_reasons=result.reasons,
        features=features,
        idempotency_key=idempotency_key,
        source="api",
        latency_ms=latency_ms,
        scored_at=utc_now(),
    )
    db.add(score)
    db.flush()
    case = None
    if result.band == "high":
        case = ReviewCase(risk_score_id=score.id, return_id=ret.id, status="open")
        db.add(case)
        db.flush()
    return score, case


def score_return(
    db: Session,
    scorer: ReturnScorer,
    cache: HistoryCache,
    req: ScoreRequest,
    *,
    idempotency_key: str | None = None,
    dry_run: bool = False,
) -> ScoreOutcome:
    started = time.perf_counter()
    if idempotency_key and not dry_run:
        replay = _replay(db, idempotency_key)
        if replay is not None:
            return replay

    new, item_id = _new_return(db, req)
    history = get_history(db, cache, req.customer_id)
    frame = build_features(history, new)
    result = scorer.score_frame(frame, lambda: active_rules(db))[0]  # rules read only if needed
    features = feature_snapshot(frame.iloc[0])
    latency_ms = round((time.perf_counter() - started) * 1000, 2)

    if dry_run:
        return ScoreOutcome(
            ScoreResponse(
                return_id=None,
                customer_id=req.customer_id,
                score=result.score,
                fraud_probability=result.fraud_probability,
                band=result.band,
                action=result.action,
                reasons=result.reasons,
                scorer=result.scorer,
                model_version=result.model_version,
                review_case_id=None,
                scored_at=utc_now(),
                latency_ms=latency_ms,
                dry_run=True,
            )
        )

    try:
        score, case = _save(db, new, item_id, result, features, idempotency_key, latency_ms)
        db.commit()
    except IntegrityError:
        # Two identical requests raced: the other one saved first. Answer with its result.
        db.rollback()
        replay = _replay(db, idempotency_key) if idempotency_key else None
        if replay is not None:
            return replay
        if db.scalar(select(Return.id).where(Return.order_item_id == item_id)) is not None:
            raise ConflictError("This item was already returned.") from None
        raise
    cache.invalidate(req.customer_id)
    log.info(
        "return scored",
        extra={
            "return_id": score.return_id,
            "score": score.score,
            "band": score.band,
            "scorer": score.scorer,
            "latency_ms": latency_ms,
        },
    )
    return ScoreOutcome(response_from_row(score, case.id if case else None, latency_ms=latency_ms))


def compare_request(
    db: Session,
    scorer: ReturnScorer,
    comparison: ModelComparison,
    cache: HistoryCache,
    req: ScoreRequest,
) -> Comparison:
    """What every model, and the rule baseline, would say about a new return.
    Nothing is saved; the production model's answer is the one /score/return gives."""
    new, _ = _new_return(db, req)
    frame = build_features(get_history(db, cache, req.customer_id), new)
    opinions = comparison.opinions(frame, scorer.family)
    opinions.append(rule_opinion(frame.iloc[0], active_rules(db)))
    note = None if len(opinions) > 1 else "No comparison models found. Run the setup again."
    return Comparison(return_id=None, opinions=ordered(opinions), note=note)
