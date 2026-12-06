"""Every candidate must train, predict probabilities and explain itself with SHAP
values that add up to its own raw score."""

import numpy as np
import pandas as pd
import pytest

from returnguard_ml.model.dataset import CATEGORICAL_FEATURES, MODEL_FEATURES, encode_categoricals
from returnguard_ml.model.zoo import (
    CANDIDATES,
    Candidate,
    CatBoostCandidate,
    LightGBMCandidate,
    RandomForestCandidate,
    XGBoostCandidate,
)


def _frame(n: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    df = pd.DataFrame({c: rng.random(n) for c in MODEL_FEATURES})
    df["reason"] = rng.choice(["size_issue", "defective", "changed_mind"], n)
    df["category_group"] = rng.choice(["fashion", "home"], n)
    df["payment_type"] = rng.choice(["credit_card", "boleto"], n)
    df.loc[::17, "payment_type"] = None  # some missing categories
    df.loc[::13, "price"] = np.nan  # and some missing numbers
    signal = 3 * df["days_to_return"] + (df["reason"] == "changed_mind") - 2
    df["is_fraud"] = (rng.random(n) < 1 / (1 + np.exp(-2 * signal))).astype(int)
    return encode_categoricals(df)


FAST = {
    LightGBMCandidate: {"n_estimators": 30, "num_leaves": 7},
    XGBoostCandidate: {"n_estimators": 30, "max_depth": 3},
    CatBoostCandidate: {"n_estimators": 30, "depth": 3},
    RandomForestCandidate: {"n_estimators": 20, "max_depth": 4},
}


@pytest.mark.parametrize("cls", CANDIDATES, ids=lambda c: c.name)
def test_candidate_trains_predicts_and_explains(cls: type[Candidate]) -> None:
    train, test = _frame(400, 0), _frame(60, 1)
    cand = cls(seed=0)
    cand.fit(train, None, FAST[cls])
    p = cand.predict(test)
    assert p.shape == (60,)
    assert ((p >= 0) & (p <= 1)).all()
    contrib = cand.contributions(test)
    assert contrib.shape == (60, len(MODEL_FEATURES) + 1)
    # The most predictive feature should carry the most SHAP weight.
    mean_abs = np.abs(contrib[:, :-1]).mean(axis=0)
    assert MODEL_FEATURES[int(mean_abs.argmax())] == "days_to_return"


@pytest.mark.parametrize("cls", CANDIDATES, ids=lambda c: c.name)
def test_shap_values_add_up_to_the_score(cls: type[Candidate]) -> None:
    train, test = _frame(400, 0), _frame(30, 1)
    cand = cls(seed=0)
    cand.fit(train, None, FAST[cls])
    total = cand.contributions(test).sum(axis=1)
    p = cand.predict(test)
    if cls is RandomForestCandidate:  # a forest's SHAP is on the probability scale
        np.testing.assert_allclose(total, p, atol=1e-6)
    else:  # boosting SHAP is on the log-odds scale
        np.testing.assert_allclose(total, np.log(p / (1 - p)), atol=1e-4)


@pytest.mark.parametrize("cls", [c for c in CANDIDATES if c is not RandomForestCandidate],
                         ids=lambda c: c.name)  # fmt: skip
def test_boosters_early_stop(cls: type[Candidate]) -> None:
    cand = cls(seed=0)
    cand.fit(_frame(400, 0), _frame(200, 2), {**FAST[cls], "n_estimators": 2000})
    assert cand.best_iteration is not None
    assert 1 <= cand.best_iteration < 2000
    assert cand.final_params({"a": 1}, 7) == {"a": 1, "n_estimators": 7}


def test_categoricals_are_listed() -> None:
    assert set(CATEGORICAL_FEATURES) <= set(MODEL_FEATURES)
