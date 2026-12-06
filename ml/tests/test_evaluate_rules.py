from pathlib import Path

import pandas as pd

from returnguard_ml.data.simulate import SimConfig, load_olist, simulate
from returnguard_ml.evaluate_rules import metrics, score_all
from returnguard_ml.features import build_return_features


def test_rule_baseline_end_to_end(fake_olist_dir: Path) -> None:
    cfg = SimConfig(seed=3, n_customers=100)
    data = simulate(load_olist(fake_olist_dir, cfg), cfg)
    feats = build_return_features(data.returns, data.orders, data.customers)
    scored = score_all(feats)
    assert len(scored) == len(data.returns)
    assert scored["rule_score"].between(0, 100).all()
    m = metrics(scored)
    assert 0.0 <= m["pr_auc"] <= 1.0
    assert m["fraud_refund_held"] <= m["fraud_refund_total"]
    assert isinstance(scored["rule_band"].iloc[0], str)
    assert set(scored["rule_band"]) <= {"low", "medium", "high"}
    assert pd.api.types.is_integer_dtype(scored["rule_score"])
