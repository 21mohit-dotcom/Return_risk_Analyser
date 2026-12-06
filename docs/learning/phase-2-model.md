# Phase 2 learning guide: the fraud model

This guide explains what Phase 2 built, why each step is there, and how to talk
about it in an interview. Read it with `ml/src/returnguard_ml/model/` open next
to it. The numbers come from `docs/results/model_comparison.md`.

---

## 1. The big picture

```
data/processed/*.csv
        │
        ▼
model/dataset.py   one row per return, built only from facts known before it
        │          (point-in-time features), then split by time
        ▼
 ┌─────────── train (before Mar 2018) ───────────┐ valid (Mar to May) │ test (Jun to Aug)
 │ rules · logistic regression · LightGBM         │ tune, calibrate,   │ scored ONCE
 │ Optuna searches LightGBM settings              │ pick threshold     │
 └────────────────────────────────────────────────┘
        │
        ▼
model/train.py ─► docs/results/model_comparison.md   (the comparison table)
              ─► models/returnguard_lgbm.joblib     (Phase 3's API loads this)
              ─► mlruns/                            (every run, in MLflow)
```

Headline: on the test months the model reaches **PR-AUC 0.70 against 0.36 for
the rules**, catches **83% of fraud instead of 35%**, and cuts the total cost of
fraud plus reviews from **R$ 25,135 to R$ 11,126**.

## 2. Framing the problem

- **Unit of prediction:** one return request, at the moment it is made.
- **Label:** `is_fraud`, known only after the warehouse inspects the parcel
  (about 7 days later). It is noisy on purpose: 10% of fraud was never caught.
- **Decision:** approve now, or hold for an analyst. So the output we need is a
  *probability* (to price the decision) plus *reasons* (for the analyst).
- **Class balance:** 11% fraud. Accuracy is useless here: "everything is honest"
  scores 89%.

## 3. Leakage: the five traps we avoided

Leakage means the model sees something during training that it will not have
when it runs for real. It is the number one reason offline results do not hold
up in production, and the most common ML interview question.

| Trap | What would leak | What we do |
|---|---|---|
| Future history | Counting orders or returns that happen after this return | Every history feature uses `requested_at < T` (tests in `test_model_dataset.py`) |
| Pending outcomes | A past return whose inspection had not finished yet | Only inspections with `inspected_at < T` count |
| This return's own result | `inspection_result` of the return being scored | Listed in `FORBIDDEN_FEATURES`; a test checks none is a feature |
| Untimed fields | This order's review score: Olist gives no timestamp, so we cannot prove it was written before the return | Left out |
| Unknown labels | Training on returns whose label was not known by the cut-off | `time_split` drops them (326 rows) |

Interview line: *"For every feature I asked: would the system have this value at
the moment the customer clicks Return? If I could not prove yes, it stayed out."*

## 4. Why a time split, not a random split

A random split puts June returns in training and May returns in testing, so the
model trains on the future. It also hides drift (next section). We train on the
past, tune on the next three months, and test once on the latest three, exactly
like the model will be used. Hyperparameter tuning uses **expanding-window
folds** (train before Dec, validate Dec to Feb; train before Mar, validate Mar to
May): time-series cross-validation that never trains on the future.

## 5. The biggest lesson: feature drift

The first LightGBM run scored test PR-AUC **0.51**, worse than plain logistic
regression (0.58). The cause was two features that only grow with calendar time:

| Feature | Train median | Test median |
|---|---|---|
| `account_age_days` | 305 | 557 |
| `orders_before` | 3 | 10 |

A tree learns hard thresholds such as "account younger than 200 days is risky".
By the test months almost every account is older than that, so the threshold
stops meaning anything. Logistic regression degraded more gently because it
uses a smooth slope instead of a cut.

The fix was to replace them with features that mean the same thing in any month:
`signup_to_first_order_days` (abusers often sign up and buy within days) and
`orders_per_30d`. Test PR-AUC jumped to **0.70**. Both runs are in MLflow, which
is exactly what experiment tracking is for.

Interview line: *"Tree models do not extrapolate. Any feature whose distribution
shifts with time needs to be normalised, or the model will silently decay."*

## 6. The models, simplest first

| Model | Test PR-AUC (95% CI) | Why it is here |
|---|---|---|
| Rule baseline | 0.357 (0.31 to 0.41) | What the business has today |
| Logistic regression | 0.618 (0.56 to 0.68) | Simple, explainable ML; proves the features work |
| LightGBM, default settings | 0.691 (0.63 to 0.75) | Trees capture interactions ("fast return AND vague reason") |
| LightGBM, tuned with Optuna | 0.700 (0.64 to 0.76) | Best, but only slightly |

Always build the ladder. If the fancy model does not beat the simple one, you
have learnt something about the data (as with drift above).

**Be honest about noise.** The intervals come from bootstrapping the test set.
Tuning added about 0.01, and the intervals overlap, so tuning is not a proven
win here. Fraud is rare (about 240 cases in test), so a few points of PR-AUC can be
luck. Saying this out loud in an interview is a strength.

## 7. Metrics that matter for fraud

- **PR-AUC (average precision):** area under the precision-recall curve. It
  focuses on the rare class; a random model scores the fraud rate (0.11).
- **ROC-AUC** looks flattering on imbalanced data (rules already score 0.80),
  because it gives as much weight to the many easy honest returns.
- **Recall at 80% precision:** "if analysts accept 1 false alarm in 5, how much
  fraud do we catch?" Rules: 0%. Model: 37%.
- **Precision in the top 5%:** the quality of the first page of the review queue.

## 8. Optuna in one paragraph

Optuna tries settings (tree size, learning rate, regularisation), scores each
trial on the time folds, and uses a TPE sampler to propose the next trial near
the good ones instead of searching a grid. The number of trees is not searched:
**early stopping** adds trees until the validation log loss stops improving. Each
trial is logged as a nested MLflow run.

## 9. Calibration: making 0.3 mean 30%

The threshold and the expected-value rule below multiply the probability by
money, so it must be a real probability. **Platt scaling** fits a tiny logistic
regression on the model's log-odds, using the validation months. It never
changes the ranking (PR-AUC is identical), only the scale.

Here LightGBM was already close (expected calibration error 0.015 before, 0.013
after) because it trains on log loss without class weights. Calibration matters
much more if you use `scale_pos_weight` or oversampling, which push every score
up. Know both facts. Platt scaling has two parameters, so it is safe with a few
hundred fraud cases; isotonic regression is more flexible but needs more data.

## 10. Choosing the threshold with money

Each outcome gets a price in R$ (`CostModel` in `metrics.py`; these are
assumptions, so they are written down and easy to change):

| | Approved | Held |
|---|---|---|
| Fraud | lose the refund | R$ 8 review |
| Honest | nothing | R$ 8 review + R$ 20 customer friction |

We try every cut-off on the validation months and keep the cheapest (0.20), then
apply it unchanged to test. A second policy uses the refund itself: hold when
`p × refund > 8 + (1 − p) × 20`, so a R$ 900 phone is held at a lower probability
than a R$ 30 T-shirt. Both cut the cost by about 64% against no screening.

| Test months | Held | Fraud caught | Total cost |
|---|---|---|---|
| No screening | 0 | 0% | R$ 30,899 |
| Rules: Medium and High | 222 | 35% | R$ 25,135 |
| Model, cost-optimal threshold | 373 | 83% | R$ 11,126 |

## 11. SHAP reason codes

SHAP splits one prediction into a push from each feature, and the pushes add up
exactly to the model's score. LightGBM computes them itself with
`predict(..., pred_contrib=True)` (the same TreeSHAP algorithm as the `shap`
library, without the extra dependency). `explain.py` takes the three largest
positive pushes and turns them into sentences:

> first order came 9 days after signing up; returned 1 day after delivery;
> reason text is vague

Analysts trust a queue they can read, and regulators in many countries expect a
reason for an adverse decision. Global importance (mean absolute SHAP) is in the
report.

**Limitation to mention:** the top feature, `signup_to_first_order_days`, is
strong partly because the simulator gave abusers fresh accounts. Real fraud
teams do see this signal, but weaker. The model can only learn what the data
contains.

## 12. MLflow

Every run logs its settings, metrics, the report and the model file to
`mlruns/` (a local SQLite database, not committed). `make mlflow` opens the UI at
http://127.0.0.1:5000, where you can sort runs by `test_pr_auc` and compare the
drifting and fixed feature sets side by side. In Phase 6 the same tracking moves
to a hosted server and adds a model registry.

## 13. Run it yourself (Windows: Git Bash, or PowerShell without `make`)

```bash
make data        # Phase 1 CSVs, if you do not have them
make train       # about 1 minute; writes the report and the model
make mlflow      # browse the runs
make test-ml     # lint, types and tests
```

## 14. Exercises

1. Put `account_age_days` back into `MODEL_FEATURES` and re-run. Find both runs
   in MLflow and explain the gap.
2. Change `honest_friction_cost` to 100. What happens to the threshold and the
   number of held returns? Why?
3. Set `scale_pos_weight=8` in `fit_lgbm` and compare the calibration table with
   and without the Platt step.
4. Add a feature you think is predictive. Write the leakage test first.

## 15. Interview questions you can now answer

- What is data leakage? Give three concrete examples from your project.
- Why a time-based split for fraud? What is an expanding-window fold?
- Your model's offline score dropped on recent data. How do you find out why?
  (Compare feature distributions across time; here, cumulative counts drifted.)
- Why PR-AUC and not accuracy or ROC-AUC on 11% positives?
- How do you choose a decision threshold? (Price the errors; optimise on
  validation; never on test.)
- What does calibration do, and when do you need it?
- How does SHAP work, and how would you show an analyst why a return was held?
- Your tuned model beats the default by 0.01. Is that real? (Bootstrap interval.)
- How would you deploy and monitor this? (Phase 3 to 6: an API that loads
  `ReturnRiskModel`, a rule fallback, logging of scores, drift checks, retraining.)
