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
 │ reference: rules · logistic regression         │ tune, calibrate,   │ scored ONCE
 │ race: Random Forest · LightGBM · XGBoost ·     │ pick threshold,    │
 │       CatBoost, 40 Optuna trials each          │ pick the winner    │
 └────────────────────────────────────────────────┘
        │
        ▼
model/train.py ─► docs/results/model_comparison.md   (the comparison table)
              ─► models/returnguard_model.joblib    (the winner; Phase 3's API loads this)
              ─► mlruns/                            (every run, in MLflow)
```

Headline: on the test months the winning model (CatBoost) reaches **PR-AUC
0.70 against 0.36 for the rules**, catches **82% of fraud instead of 35%**, and
cuts the total cost of fraud plus reviews from **R$ 25,135 to R$ 11,568**.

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

## 6. The models, simplest first, then a fair race

Always build a ladder from simple to complex. If the fancy model does not beat
the simple one, you have learnt something about the data (as with drift above).

| Model | Family, in one line | Tuning score | Test PR-AUC (95% CI) |
|---|---|---|---|
| Rule baseline | Hand-written points (Phase 1) | n/a | 0.357 (0.31 to 0.41) |
| Logistic regression | One weight per feature, a straight line | n/a | 0.618 (0.56 to 0.68) |
| Random Forest | Hundreds of deep trees built independently, then they vote (bagging) | 0.703 | 0.679 (0.61 to 0.75) |
| LightGBM | Trees built one after another, each fixing the last one's mistakes (boosting); grows the best leaf first | 0.713 | 0.700 (0.64 to 0.76) |
| XGBoost | Boosting, grows trees level by level; the classic Kaggle winner | 0.716 | 0.696 (0.63 to 0.76) |
| **CatBoost (winner)** | Boosting with symmetric trees and clever handling of categories | **0.721** | 0.700 (0.63 to 0.76) |

**How the race was kept fair** (`model/zoo.py`, `tune()` in `train.py`): every
candidate sees the same features, the same two expanding time folds, the same
40 Optuna trials, the same calibration and the same cost-based threshold rule.

**How the winner was chosen:** by the *tuning score* (mean PR-AUC on the time
folds), never by the test score. If you pick the model with the best test score,
you have used the test set to make a decision, and its score is no longer an
honest estimate. This is called *selection bias* or "overfitting to the test
set", and it is a favourite interview trap.

**Be honest about noise.** The intervals come from bootstrapping the test set.
The three boosting models are within 0.004 PR-AUC of each other and their
intervals overlap almost completely: they are tied. XGBoost even had the lowest
test cost (R$ 10,775 against CatBoost's R$ 11,568). Fraud is rare (about 240
cases in test), so differences this small are luck. What is *not* luck: every
tree model beats logistic regression, and everything beats the rules. Saying
this out loud in an interview is a strength.

Why boosting usually beats a forest on tabular data: a forest averages many
independent trees, which reduces variance; boosting builds trees in sequence to
reduce bias, so it squeezes out more signal when there is a lot of it.

## 7. Metrics that matter for fraud

- **PR-AUC (average precision):** area under the precision-recall curve. It
  focuses on the rare class; a random model scores the fraud rate (0.11).
- **ROC-AUC** looks flattering on imbalanced data (rules already score 0.80),
  because it gives as much weight to the many easy honest returns.
- **Recall at 80% precision:** "if analysts accept 1 false alarm in 5, how much
  fraud do we catch?" Rules: 0%. CatBoost: 47%.
- **Precision in the top 5%:** the quality of the first page of the review queue.

## 8. Optuna in one paragraph

Optuna tries settings (tree size, learning rate, regularisation), scores each
trial on the time folds, and uses a TPE sampler to propose the next trial near
the good ones instead of searching a grid. For the boosting models the number of
trees is not searched: **early stopping** adds trees until the validation log
loss stops improving. A forest has no early stopping (its trees are independent),
so it gets a fixed 300 trees. Each trial is logged as a nested MLflow run, so you
can compare all 160 trials in the UI.

## 9. Calibration: making 0.3 mean 30%

The threshold and the expected-value rule below multiply the probability by
money, so it must be a real probability. **Platt scaling** fits a tiny logistic
regression on the model's log-odds, using the validation months. It never
changes the ranking (PR-AUC is identical), only the scale.

Here CatBoost was already close (expected calibration error 0.018 before, 0.014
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

Each model gets its own cut-off: we try every one on the validation months and
keep the cheapest (0.23 for CatBoost), then apply it unchanged to test. A second
policy uses the refund itself: hold when `p × refund > 8 + (1 − p) × 20`, so a
R$ 900 phone is held at a lower probability than a R$ 30 T-shirt. Both cut the
cost by about 63 to 65% against no screening.

| Test months | Held | Fraud caught | Total cost |
|---|---|---|---|
| No screening | 0 | 0% | R$ 30,899 |
| Rules: Medium and High | 222 | 35% | R$ 25,135 |
| CatBoost, cost-optimal threshold | 353 | 82% | R$ 11,568 |
| CatBoost, expected-value rule | 363 | 80% | R$ 10,849 |

## 11. SHAP reason codes

SHAP splits one prediction into a push from each feature, and the pushes add up
exactly to the model's score (`test_model_zoo.py` checks this for every model).
Each library computes them its own way: CatBoost's `ShapValues`, LightGBM's
`pred_contrib`, XGBoost's `pred_contribs`, and the `shap` library for the
forest. All use the same TreeSHAP algorithm. `explain.py` takes the three largest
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
make train       # 15 to 20 minutes (4 models x 40 trials); writes the report and the model
make mlflow      # browse the runs
make test-ml     # lint, types and tests
```

## 14. Exercises

1. Put `account_age_days` back into `MODEL_FEATURES` and re-run. Find both runs
   in MLflow and explain the gap.
2. Change `honest_friction_cost` to 100. What happens to the threshold and the
   number of held returns? Why?
3. Add `"scale_pos_weight": 8` to `XGBoostCandidate.suggest` and compare the
   calibration of its raw and calibrated scores.
4. Add a fifth candidate to `zoo.py` (for example scikit-learn's
   `HistGradientBoostingClassifier`). The race and the report pick it up.
5. Add a feature you think is predictive. Write the leakage test first.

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
- Three models score within 0.004 of each other. Which do you ship, and how do
  you choose without cheating? (Tuning score on validation folds; bootstrap
  intervals show it is a tie; then prefer the simpler or cheaper one to run.)
- Random Forest vs gradient boosting: what is the difference? (Bagging reduces
  variance; boosting reduces bias.) Why might CatBoost suit categorical data?
- How would you deploy and monitor this? (Phase 3 to 6: an API that loads
  `ReturnRiskModel`, a rule fallback, logging of scores, drift checks, retraining.)
