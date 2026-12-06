"""The rule baseline's weights. Everyone can read them; only admins can change them.

These rules score returns whenever the model is unavailable (the fallback).
"""

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import AdminUser, CurrentUser, DbSession
from app.models import Rule
from app.schemas.rules import RuleOut, RuleUpdate
from app.services.errors import NotFoundError

router = APIRouter(prefix="/rules", tags=["rules"])


@router.get("")
def get_rules(db: DbSession, _: CurrentUser) -> list[RuleOut]:
    return [RuleOut.model_validate(r) for r in db.scalars(select(Rule).order_by(Rule.id))]


@router.put(
    "/{rule_id}",
    responses={403: {"description": "Admins only"}, 404: {"description": "Rule not found"}},
)
def update_rule(rule_id: int, body: RuleUpdate, db: DbSession, _: AdminUser) -> RuleOut:
    rule = db.get(Rule, rule_id)
    if rule is None:
        raise NotFoundError(f"Rule {rule_id} not found.")
    if body.weight is not None:
        rule.weight = body.weight
    if body.enabled is not None:
        rule.enabled = body.enabled
    db.commit()
    return RuleOut.model_validate(rule)
