"""Shared pytest fixtures.

Two kinds of tests:
- unit tests: no database, run anywhere in a second;
- `integration` tests: need Postgres and Redis (docker compose up -d db redis).
  They load the small fake dataset from tests/factory.py into Postgres.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import fakeredis
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from returnguard_ml.model.dataset import MODEL_FEATURES, build_model_frame, load_tables
from returnguard_ml.model.metrics import CostModel
from returnguard_ml.model.predict import PlattCalibrator, ReturnRiskModel
from returnguard_ml.model.zoo import CatBoostCandidate

from app.api.deps import get_cache, get_comparison, get_scorer
from app.core.config import settings
from app.db.seed import seed
from app.db.session import SessionLocal
from app.jobs.create_user import DEMO_USERS, upsert_user
from app.main import create_app
from app.ml.cache import HistoryCache
from app.ml.compare import ModelComparison
from app.ml.scorer import ReturnScorer
from tests.factory import write_dataset

BACKEND_DIR = Path(__file__).resolve().parents[1]
API_KEY = "test-service-key"


@pytest.fixture(autouse=True)
def _no_rate_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests log in and score far faster than any person; tests/test_rate_limit.py
    switches limits back on with a fresh in-memory counter."""
    monkeypatch.setattr(settings, "rate_limit_enabled", False)


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


@pytest.fixture(scope="session")
def dataset_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_dataset(tmp_path_factory.mktemp("dataset"))


@pytest.fixture(scope="session")
def tiny_model(dataset_dir: Path) -> ReturnRiskModel:
    """A real CatBoost model, trained in a second on the fake data, with the same
    class the training pipeline saves. Good enough to exercise the real code path."""
    frame = build_model_frame(load_tables(dataset_dir))
    estimator = CatBoostCandidate(seed=0)
    estimator.fit(frame, None, {"n_estimators": 60, "depth": 3, "learning_rate": 0.1})
    calibrator = PlattCalibrator().fit(
        estimator.predict(frame), frame["is_fraud"].to_numpy(dtype=int)
    )
    return ReturnRiskModel(
        estimator=estimator,
        calibrator=calibrator,
        features=list(MODEL_FEATURES),
        threshold=0.3,
        cost=CostModel(),
        metadata={"model_family": "CatBoost", "trained_at": "2026-01-01T00:00:00"},
    )


@pytest.fixture
def model_scorer(tiny_model: ReturnRiskModel) -> ReturnScorer:
    return ReturnScorer(tiny_model, "catboost-test", medium_ratio=0.5)


@pytest.fixture
def fake_cache() -> HistoryCache:
    return HistoryCache(fakeredis.FakeRedis(), ttl_seconds=600)


@pytest.fixture
def seeded_db(dataset_dir: Path) -> Path:
    """Migrate to head and (re)load the fake dataset plus the demo users."""
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    seed(dataset_dir)
    from app.db.session import engine
    from app.services.customer_features import refresh_customer_features

    with engine.begin() as conn:
        refresh_customer_features(conn)
    with SessionLocal() as db:
        for email, name, role, password in DEMO_USERS:
            upsert_user(db, email, name, role, password)
    return dataset_dir


def make_client(
    scorer: ReturnScorer, cache: HistoryCache, comparison: ModelComparison | None = None
) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_scorer] = lambda: scorer
    app.dependency_overrides[get_cache] = lambda: cache
    # No comparison models unless a test brings its own (never the developer's models/).
    empty = ModelComparison(Path("/nonexistent"), 0.5)
    app.dependency_overrides[get_comparison] = lambda: comparison or empty
    return TestClient(app)


@pytest.fixture
def api(
    seeded_db: Path,
    model_scorer: ReturnScorer,
    fake_cache: HistoryCache,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    """A client on a freshly seeded database, scoring with the tiny real model."""
    monkeypatch.setattr(settings, "service_api_keys", [API_KEY])
    with make_client(model_scorer, fake_cache) as c:
        yield c


def login(client: TestClient, role: str = "analyst") -> dict[str, str]:
    email, _, _, password = next(u for u in DEMO_USERS if u[2] == role)
    r = client.post("/api/v1/auth/login", data={"username": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
