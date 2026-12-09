"""Demo only: decide open review cases the way a review team would, to feed the loop.

    uv run python -m app.jobs.demo_reviews --cases 300
    docker compose run --rm retrain python -m app.jobs.demo_reviews --cases 300

A fresh demo database has a full review queue but no verdicts, so retraining has
nothing new to learn from. This job plays the analyst: for a random sample of
open cases it records the verdict a careful reviewer would reach (the return's
inspection label), with a small share of honest mistakes. Each verdict goes
through the same service as a click in the dashboard, so the return status and
customer summary update exactly as they would in real use.
"""

from __future__ import annotations

import argparse

import numpy as np
from sqlalchemy import select

from app.core.config import settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.jobs.create_user import DEMO_USERS
from app.models import ReviewCase, SimReturnLabel, User
from app.services.review import decide


def main() -> None:
    configure_logging(settings.log_level)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=int, default=300, help="open cases to decide")
    parser.add_argument("--error-rate", type=float, default=0.05, help="share of wrong verdicts")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    rng = np.random.default_rng(args.seed)

    with SessionLocal() as db:
        analyst = db.scalar(select(User).where(User.email == DEMO_USERS[0][0]))
        if analyst is None:
            raise SystemExit("Demo analyst missing: run python -m app.jobs.create_user --demo")
        open_cases = db.execute(
            select(ReviewCase.id, SimReturnLabel.is_fraud)
            .join(SimReturnLabel, SimReturnLabel.return_id == ReviewCase.return_id)
            .where(ReviewCase.status == "open")
            .order_by(ReviewCase.id)
        ).all()
        if not open_cases:
            raise SystemExit("No open review cases.")
        picks = rng.choice(len(open_cases), size=min(args.cases, len(open_cases)), replace=False)
        fraud = 0
        for i in sorted(picks):
            case_id, truth = open_cases[int(i)]
            verdict = bool(truth) != (rng.random() < args.error_rate)
            decide(db, case_id, analyst, "fraud" if verdict else "legit", None)
            fraud += verdict
    print(f"decided {len(picks)} cases: {fraud} fraud, {len(picks) - fraud} legit")


if __name__ == "__main__":
    main()
