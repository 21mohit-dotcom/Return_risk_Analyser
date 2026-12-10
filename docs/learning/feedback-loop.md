# The feedback loop: how analyst decisions retrain the model

Simple-words guide for the **Retraining** tab on the Model page
(`/model?tab=retraining`) and the `retrain` job. Read it before an interview.

## 1. The idea in one paragraph

The model holds risky returns. An analyst looks at each held return and says
**fraud** or **legit**. That decision is a new, real label. Real fraud teams
(Amazon, Stripe Radar, banks) feed these labels back into training, so the model
learns from its own mistakes. But a new model is never trusted blindly: it must
beat (or at least match) the current model on data that neither model was trained
on. Only then does it go live.

```
 score ──▶ hold ──▶ analyst decides ──▶ label saved (review_cases)
   ▲                                          │
   │                                          ▼
 live model ◀── promote if not worse ◀── retrain job (challenger vs champion)
```

## 2. Words you must know

| Word | Meaning |
|---|---|
| **Champion** | The model that is live now. |
| **Challenger** | The new model the retrain job just trained. |
| **Holdout** | Returns kept aside. No model ever trains on them. Both models are tested here. |
| **Promotion gate** | The rules the challenger must pass to replace the champion. |
| **Label source** | Where a label came from: `analyst` (a reviewer's verdict) or `inspection` (warehouse outcome). |

## 3. Where the labels come from

Every return can have two labels:

1. **Inspection**: what the warehouse found when the item came back. In this
   project it is the simulated truth in `sim_return_labels`.
2. **Analyst verdict**: the decision in `review_cases.decision`.

Rule: **the analyst verdict wins** when both exist. Why? It is the decision the
business actually acted on (refund refused or paid), and a brand-new return that
came in through the API has no inspection yet, so the verdict is its only label.

The tab also counts **"Disagree with inspection"**: verdicts that differ from the
inspection label. In a real team, a high number here means reviewers need
training, or the inspection process is wrong. Both are worth a look.

## 4. How the data is split (the most important part)

Code: `backend/app/ml/retrain.py`, function `split`.

```
older returns (before 2018-06-01)  ──────────────▶ training
recent returns (from 2018-06-01)
   ├── 50% of customers ─────────────────────────▶ HOLDOUT (never trained on, by any run)
   └── other 50% ────────────────────────────────▶ training  ← most analyst labels land here
then 20% of all non-holdout customers ───────────▶ calibration (threshold + Platt scaling)
```

Three design choices, and why:

- **2018-06-01** is where the original model's knowledge ends (the start of its
  test period). So the champion never saw any holdout return. A fair test.
- **Split by customer, not by return.** If one customer's returns were on both
  sides, the model could "remember" that customer. Splitting by customer stops
  this leak.
- **A fixed hash (BLAKE2) of the customer id.** The same customer always lands on
  the same side, so **every run uses the same holdout**. Runs can be compared, and
  a holdout return can never sneak into a later run's training data.
  (We first tried CRC32. It gave similar ids similar values, so every 5th customer
  landed in the same group. A real hash fixed it. Nice small story for an interview.)

Why not a pure time split like in Phase 2? The review queue only covers the most
recent months. With a time split, the holdout would eat exactly those months and
no analyst label would ever reach training. The customer split keeps recent
labels on both sides without leaking.

## 5. What the retrain job does

Code: `backend/app/jobs/retrain.py`.

1. Read every return from Postgres and build features with the **same training
   code** (`build_model_frame`). No copy of the feature logic, so no skew.
2. Attach labels (section 3) and split (section 4).
3. Train the challenger: **same model family and same settings** as the champion
   (CatBoost or XGBoost, whatever is live). No Optuna search. It takes about 10
   seconds. A full model search (15+ minutes) is a different, rarer job.
4. Calibrate it and choose its cost-optimal threshold on the calibration rows.
5. Score both models on the holdout, each at **its own** threshold.
6. Promotion gate (section 6).
7. If promoted: copy the old model into `models/retraining/archive/` (so you can
   roll back by copying a file), then swap the new file in with one atomic rename.
8. Save the run in `models/retraining/runs.json`. The dashboard reads it.

**Trigger:** a run needs at least 20 new verdicts since the last run (`--force`
skips this). Retraining on 2 new labels is wasted compute.

## 6. The promotion gate

| Check | Rule | Why |
|---|---|---|
| PR-AUC | challenger may drop at most 0.005 | PR-AUC is our main ranking metric. A tiny drop is noise. |
| Cost | challenger's holdout cost (R$) must not be higher | The business cares about money, not AUC. |

Both must pass. Every check is saved with its numbers, so anyone can audit why a
model went live or not.

**Real example from a local run:** the challenger had better PR-AUC (0.743 vs
0.734) but at its own threshold it cost R$285 more on the holdout. The gate kept
the champion. Interview line: *"A better ranking metric is not enough. The
threshold the new model picked on its small calibration set was worse for money,
so we did not ship it."*

Another real result: with 5% wrong analyst verdicts mixed in, the challenger lost
PR-AUC and was kept. Bad labels make a worse model, and the gate caught it.

## 7. How the new model goes live without a restart

Code: `backend/app/api/deps.py`, `get_scorer`.

On every request the API checks the model file's modified time (one `stat()`
call, microseconds). If the file changed, it loads the new model once (with a lock,
so two requests do not load it twice). The next score uses the new version, and
`model_version` in every score shows which model made it.

## 8. Honest limits (say these before the interviewer does)

- **Simulated data.** Here the inspection label exists for every old return, so
  analyst verdicts mostly repeat what we already know. On real data, inspection
  and chargeback labels arrive weeks late, and analyst verdicts are often the only
  fresh labels. That is where the loop pays off most.
- **Selection bias.** Analysts only see returns the model held. The model never
  gets verdicts on returns it approved. Real teams fix this with a small random
  sample of approved returns sent to review ("exploration" or "control group").
  A good next step for this project.
- **Small holdout.** About 1,000 returns and 120 fraud cases. A PR-AUC gap of 0.01
  can be luck (see the bootstrap intervals on the Candidates tab).
- **Hyperparameters are frozen.** If the data changes a lot, run the full model
  search again (`RETRAIN=1` setup).

## 9. Try it (Windows PowerShell)

```powershell
git pull
docker compose up -d --build

# Demo only: let a "review team" decide 300 open cases (5% wrong on purpose)
docker compose run --rm retrain python -m app.jobs.demo_reviews --cases 300

# Compare without changing anything
docker compose run --rm retrain python -m app.jobs.retrain --dry-run

# The real run: retrain, compare, promote only if not worse
docker compose run --rm retrain
```

Then open http://localhost:5173/model?tab=retraining.

Want to see the gate react to label quality? Run `demo_reviews` again with
`--error-rate 0` or `--error-rate 0.2` and retrain with `--force`.

## 9b. The Retraining results page (`/retraining`)

Analysts and admins both see it in the top menu. It answers one question in
plain words: did the last retrain help or hurt, and what did we do about it?

- **The sentence at the top** is built from the run (`frontend/src/lib/retrainStory.ts`):
  frauds caught (new minus old), total cost (new minus old), and the reason from
  the failed rules. "but" when one got better and the other worse.
- **Three big numbers**: change in frauds caught, change in total cost, and the
  money effect of the decision. Switched in: R$ saved. Kept: R$ of extra cost
  avoided (or, if the new model was cheaper but failed the ranking rule, the
  saving given up).
- **Old vs new bars** for frauds caught, frauds missed, honest customers held,
  money lost to missed fraud, total cost and PR-AUC.
- **Counts** (`fraud_caught`, `fraud_missed`, `false_alarms`, `held`) are now
  saved in `runs.json`. Older runs do not have them, so the page rebuilds them
  from recall x holdout fraud and hold rate x holdout rows.

Interview line: "Every retrain is reported in business terms, frauds caught and
R$, not only PR-AUC, so a non-ML person can see the effect, good or bad."

## 10. Interview questions to practise

1. *Why not just retrain on everything and ship it?* Because a new model can be
   worse (bad labels, bad luck in the threshold). Champion vs challenger on a
   fixed holdout protects production.
2. *Why is the holdout split by customer?* To stop the model from remembering a
   customer it saw in training.
3. *Why must the holdout be the same every run?* To compare runs fairly, and so a
   holdout return never leaks into later training.
4. *Why do analyst labels override inspection labels?* They are the decision the
   business acted on, and the only label a new return has.
5. *What is the selection-bias problem with review labels?* Only held returns get
   reviewed. Fix: random review of a small share of approved returns.
6. *How do you roll back a bad model?* Copy the archived file back. The API picks
   it up on the next request.
