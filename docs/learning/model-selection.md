# How the model was chosen: the interview walkthrough

The dashboard's **Model** page (`/model`) shows the evidence the way an internal
ML tool would: neutral labels, metrics and charts, no explanations. This guide is
the explanation, in simple words, so you can talk through it in an interview.
Where each section lives on the page:

| Guide section | Page tab |
|---|---|
| 1. Split | Data and drift |
| 2. Ranking | Overview, Candidates |
| 3. Tuning | Training runs |
| 4. Class weights | Data and drift (ablation), Features (baseline coefficients) |
| 5. Drift fix | Data and drift (feature stability, ablation) |
| 6. Threshold | Threshold and cost, Overview (confusion matrix) |
| 7. Calibration | Calibration |
| 8. SHAP | Features |
 Numbers
below are from the official run (seed 42, 40 Optuna trials per model); your own
laptop run with fewer trials gives slightly different ones, and the page always
shows the numbers of the model you actually have.

## Where the page gets its numbers

```
ml/  model/train.py  ──trains──▶ models/returnguard_model.joblib     (the production model)
                      ├────────▶ models/compare/*.joblib              (every model of the race)
                      ├────────▶ docs/results/model_comparison.md     (for people reading the repo)
                      └────────▶ models/evaluation_report.json        (for the dashboard)
                                       │  written by model/evaluation.py
backend/  GET /api/v1/model/report ◀───┘  (reads the file again when it changes)
frontend/ pages/ModelPage.tsx + components/ModelCharts.tsx
```

Nothing on the page is typed in by hand. If you retrain, every number changes with it. A copy of the official report is
in `docs/results/evaluation_report.json`.

## 1. The split: by time, never at random

- Train: returns before March 2018 (4,751). Valid: March to May 2018 (2,387).
  Test: June 2018 on (2,070). Fraud is about 11% in each.
- Why not random? The model will be used on *next* month's returns. A random
  split lets it learn from June and be tested on May, which never happens in real
  life and makes scores look better than they are.
- 326 returns were dropped from train/valid because their label (the warehouse
  inspection) came after the cut date. Keeping them leaks the future.
- **Interview line:** "Every feature is computed only from what was known when the
  return was requested, by the same code the live API uses, and the split is by time."

## 2. Ranking: why PR-AUC

- Fraud is 1 in 9. "Approve everything" is 89% accurate and catches nothing, so
  accuracy is useless. ROC-AUC looks great for everyone (0.80 to 0.93) because
  the many easy honest returns inflate it.
- PR-AUC asks: as I hold more returns, how many of them are really fraud? A random
  model scores the fraud rate (0.115). Rules 0.357, logistic regression 0.618,
  the boosters about 0.70.
- **The bootstrap interval:** resample the test returns 300 times and recompute
  PR-AUC. CatBoost is 0.632 to 0.763. LightGBM and XGBoost overlap almost fully,
  so they are tied. Saying so is more credible than claiming a 0.004 win.
- **Chosen on validation, not test:** CatBoost had the best tuning score (0.721).
  LightGBM matched it on test, but switching after seeing test would turn the test
  score into another tuning score, no longer an honest estimate.

## 3. Tuning (hyperparameters)

- Optuna's TPE sampler: try a setting, score it, then propose new settings near the
  good ones. 40 trials per model, same budget for all four.
- Score of a trial = mean PR-AUC on two expanding time folds (train to Nov,
  test Dec to Feb; train to Feb, test Mar to May). One window has about 250 fraud
  cases, so its score moves by a few points by luck; averaging two windows helps.
- Boosters use early stopping: keep adding trees until validation log-loss stops
  improving for 200 rounds. CatBoost stopped at 819 trees; the final model is
  refit on all training months with that number.
- "Which settings mattered" is Optuna's fANOVA importance. For CatBoost,
  learning_rate explained 40% of the variation, l2_leaf_reg 22%.
- Observation: the best and worst trials differ by about 0.02. Good features matter
  far more than tuning.

## 4. Class weights ("how did you choose the weights?")

Controlled experiment, re-run on every training: one fixed LightGBM, only the
fraud weight changes.

| Fraud weight | Valid PR-AUC | Mean predicted (actual 10.6%) |
|---|---|---|
| 1x (used) | 0.722 | 8.9% |
| 2.8x (square root) | 0.717 | 11.5% |
| 7.9x (balanced) | 0.711 | 14.6% |

- Weighting did not improve ranking (it slightly hurt). It only shifted the raw
  probabilities up, which calibration fixes anyway.
- So: no class weights. Imbalance is handled by the **metric** (PR-AUC), by
  **calibration** (honest probabilities), and by a **cost-based threshold** (the
  decision). Random Forest could choose `class_weight="balanced"` in its search;
  Optuna picked none.
- Model *weights* in the other sense: the logistic regression's coefficients are
  on the page. On standardised inputs, weight w means one standard deviation more
  multiplies the fraud odds by e^w. `signup_to_first_order_days` has -3.15: the
  sooner the first order after signing up, the riskier.

## 5. The drift fix (your best interview story)

- `account_age_days` and `orders_before` only grow with calendar time. Median
  account age: 305 days in train, 557 in test. A tree learns "older than 300 days
  is safe", and by test time almost everyone is older than 300 days.
- Same controlled experiment: adding them drops valid PR-AUC from 0.722 to 0.645
  and test from 0.687 to 0.617. In an earlier version this pulled the trees down
  to 0.51 on test, while a random split hid it.
- Fix: replace them with features that mean the same in every month:
  `signup_to_first_order_days` and `orders_per_30d`.

## 6. The threshold: priced, not guessed

- Costs (assumptions, in `CostModel`): a missed fraud loses its refund, every hold
  costs R$8 of analyst time, holding an honest customer costs R$20 more.
- Try every cut-off on the validation months, pick the cheapest: 0.23. Then check it
  once on test: holds 17.1% of returns, catches 82% of fraud, 55% of holds are
  fraud. Cost R$11,568 vs R$30,899 with no screening.
- The cost curve is flat near the bottom, so 0.20 or 0.26 would cost about the same.
- Confusion matrix on test: 195 caught, 158 honest held, 44 missed, 1,673 approved.
- Alternative policy: hold when `p × refund > review cost + (1 − p) × friction`
  (expected loss). It cost R$10,849, because it holds expensive refunds more readily.

## 7. Calibration

- Tree scores rank well but are not true probabilities. Platt scaling fits a tiny
  logistic regression on the validation months: raw score in, probability out.
- Reliability chart: when the model says 30%, about 30% are fraud if the dots sit on
  the diagonal. ECE went 0.018 to 0.014 on test.
- Why it matters: the expected-loss rule multiplies probability by refund. That is
  only correct if 0.3 really means 3 in 10.

## 8. What the model learned (SHAP)

- SHAP splits each prediction into one push per feature, in log-odds, and they add
  up to the score exactly. Mean absolute push = importance.
- Patterns the page shows:
  - first order within 12 days of signing up: +2.1 (strongest fraud signal);
  - returned within 1 to 3 days of delivery: +0.85 (wardrobing: wear once, return);
  - stated reason `size_issue` +0.53, `changed_mind` −0.33;
  - electronics +0.52; a vague reason text +0.95;
  - any earlier failed inspection: about +0.6.
- Fraud patterns caught at the threshold: wardrobing 99%, item swap 88%,
  refund-not-returned 69%. The rules caught 16%, 0% and 0%.

## Interview questions and short answers

- **How did you choose the model?** Four model families raced with the same
  features, time folds and a 40-trial Optuna budget. I picked the best mean PR-AUC
  on the tuning folds (CatBoost, 0.721), then scored the holdout months once (0.700).
- **Why PR-AUC, not accuracy or ROC-AUC?** Fraud is about 11% of returns. Approving
  everything is 89% accurate and useless. ROC-AUC is inflated by the many easy
  legit returns; PR-AUC focuses on the returns we hold.
- **How did you choose hyperparameters?** Optuna TPE, objective = mean PR-AUC over
  two expanding time folds, early stopping on log-loss, then refit on all training
  months with the found number of trees.
- **Did you use class weights?** No. A controlled test showed weighting fraud 7.9x
  lowered PR-AUC (0.722 to 0.711) and only shifted the raw probabilities, which
  calibration corrects anyway. Imbalance is handled by the metric, calibration and
  a cost-based threshold.
- **How did you pick the threshold?** Priced each outcome (missed refund, R$8 per
  review, R$20 friction for a held legit customer) and took the cheapest cut-off on
  the validation months: 0.23. On holdout: 82% of fraud caught, 55% of holds are fraud.
- **How do you know it is not overfit?** Tuning score 0.721 vs holdout 0.700, on
  later months that played no part in any choice.
- **Any leakage or drift problems?** Account age and order count grow with calendar
  time; adding them drops holdout PR-AUC from 0.687 to 0.617. Replaced with
  features that mean the same in every month.
- **Is the difference between the top models real?** Bootstrap intervals overlap for
  LightGBM, XGBoost and CatBoost, so they are tied. I say so instead of overselling a
  0.004 gap.
- **What next?** Retrain on analyst decisions, watch drift and calibration monthly,
  and run the next model as a shadow challenger before switching.

## Exercises

1. Retrain with 5 trials:
   `docker compose --profile setup run --rm -e TRIALS=5 -e RETRAIN=1 setup`, then
   `docker compose restart api`. Which numbers on the page change, and which stay?
2. Change `review_cost` in `CostModel` to 20 and retrain. Where does the
   threshold move, and why?
3. Open section 3 for Random Forest. Why does it not have an early-stopping tree
   count?
4. Explain in two sentences why a good calibration chart does not mean a good
   ranking, and the other way round.
