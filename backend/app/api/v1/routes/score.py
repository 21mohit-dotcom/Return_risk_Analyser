"""Real-time scoring of a new return request."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, Response

from app.api.deps import Cache, Comparison, CurrentUser, DbSession, Scorer, scoring_caller
from app.core import metrics
from app.core.rate_limit import DefaultLimit, ScoreLimit
from app.db.session import engine
from app.schemas.compare import Comparison as ComparisonOut
from app.schemas.score import ScoreRequest, ScoreResponse
from app.services.customer_features import refresh_customer_features
from app.services.scoring import compare_request, score_return

router = APIRouter(prefix="/score", tags=["scoring"])


def _refresh_customer(customer_id: int) -> None:
    with engine.begin() as conn:
        refresh_customer_features(conn, customer_id)


@router.post(
    "/return",
    dependencies=[ScoreLimit],
    responses={
        404: {"description": "Order item not found"},
        409: {"description": "Item already returned"},
        422: {"description": "Request is invalid (wrong customer, not delivered, ...)"},
        429: {"description": "Too many requests from this caller; see Retry-After"},
    },
)
def score_return_endpoint(
    body: ScoreRequest,
    response: Response,
    background: BackgroundTasks,
    db: DbSession,
    scorer: Scorer,
    cache: Cache,
    caller: Annotated[str, Depends(scoring_caller)],
    idempotency_key: Annotated[
        str | None,
        Header(
            max_length=64,
            description="Any unique string. Sending the same key again returns the first "
            "answer instead of scoring (and saving) the return twice.",
        ),
    ] = None,
    dry_run: Annotated[
        bool, Query(description="Score without saving anything (for what-if tests)")
    ] = False,
) -> ScoreResponse:
    """Score a return the moment a customer asks for it.

    Returns a 0 to 100 risk score, a band, the action to take, and the top reasons.
    High-risk returns are put on hold and appear in the analyst review queue.

    Rate limited per caller: RATE_LIMIT_SCORE_SERVICE for the checkout service
    (X-API-Key, default 3000 a minute), RATE_LIMIT_SCORE_USER for people (default 60).
    """
    outcome = score_return(
        db, scorer, cache, body, idempotency_key=idempotency_key, dry_run=dry_run
    )
    result = outcome.response
    mode = "replayed" if outcome.replayed else "dry_run" if dry_run else "saved"
    metrics.observe_score(result.band, result.scorer, result.score, mode)
    if outcome.replayed:
        response.headers["Idempotent-Replayed"] = "true"
    elif not dry_run:
        # After the response is sent: update this customer's row in the customer list.
        background.add_task(_refresh_customer, body.customer_id)
    response.headers["X-Scored-By"] = outcome.response.scorer
    return outcome.response


@router.post(
    "/compare",
    dependencies=[DefaultLimit],
    responses={
        404: {"description": "Order item not found"},
        409: {"description": "Item already returned"},
        422: {"description": "Request is invalid"},
    },
)
def compare_endpoint(
    body: ScoreRequest,
    db: DbSession,
    scorer: Scorer,
    comparison: Comparison,
    cache: Cache,
    _: CurrentUser,
) -> ComparisonOut:
    """Score a return with every model and the rule baseline, without saving anything.
    Shows how much the model choice matters; production always uses one model."""
    return compare_request(db, scorer, comparison, cache, body)
