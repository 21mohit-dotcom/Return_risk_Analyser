"""Guards against the most common migration mistake: changing a model and
forgetting to generate a migration for it.

`alembic check` compares the models with the database (after migrating it to
head) and fails if they differ. In CI this turns "forgot the migration" from a
production outage into a red build.
"""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from app.db.base import Base
from app.models import Customer, Return, SimReturnLabel

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_models_are_registered_on_metadata() -> None:
    for model in (Customer, Return, SimReturnLabel):
        assert model.__tablename__ in Base.metadata.tables


@pytest.mark.integration
def test_migrations_match_models() -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    command.upgrade(config, "head")
    command.check(config)  # raises if models and migrations disagree
