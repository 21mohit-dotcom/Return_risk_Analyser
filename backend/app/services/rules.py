"""The rule baseline's settings, read from the `rules` table."""

from returnguard_ml.scoring.rules import Rule
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ml.scorer import rules_from_rows
from app.models import Rule as RuleRow


def active_rules(db: Session) -> list[Rule]:
    rows = db.execute(select(RuleRow.name, RuleRow.weight, RuleRow.enabled)).all()
    return rules_from_rows([(r.name, r.weight, r.enabled) for r in rows])
