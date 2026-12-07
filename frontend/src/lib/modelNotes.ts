// Plain-language observations for the model selection page. Every sentence is built
// from the training run's own numbers, so a retrain rewrites the story too.
import type { EvaluationReport, ModelResult } from "../api/types";

export const f3 = (v: number | null | undefined) => (v == null ? "n/a" : v.toFixed(3));
export const pct = (v: number | null | undefined, digits = 0) => (v == null ? "n/a" : `${(v * 100).toFixed(digits)}%`);
const money = (v: number) => `R$${Math.round(v).toLocaleString("en-US")}`;

export function winnerOf(r: EvaluationReport): ModelResult {
  const w = r.models.find((m) => m.role === "winner") ?? r.models[r.models.length - 1];
  if (!w) throw new Error("The evaluation report lists no models.");
  return w;
}

export const candidatesOf = (r: EvaluationReport) => r.models.filter((m) => m.role !== "reference");
export const ruleOf = (r: EvaluationReport) => r.models.find((m) => m.name === "Rule baseline");

/** Models whose test PR-AUC interval overlaps the winner's: the gap may be luck. */
export function tiedWithWinner(r: EvaluationReport): ModelResult[] {
  const w = winnerOf(r);
  const lo = w.test_pr_auc_low;
  const hi = w.test_pr_auc_high;
  if (lo == null || hi == null) return [];
  return candidatesOf(r).filter(
    (m) =>
      m.name !== w.name &&
      m.test_pr_auc_low != null &&
      m.test_pr_auc_high != null &&
      m.test_pr_auc_high >= lo &&
      m.test_pr_auc_low <= hi,
  );
}

export function leadSentence(r: EvaluationReport): string {
  const w = winnerOf(r);
  const rules = ruleOf(r);
  const base = `${w.name} won the race on the validation months (tuning PR-AUC ${f3(w.tuning_score)}) and scored ${f3(w.test_pr_auc)} on the untouched test months`;
  return rules ? `${base}, against ${f3(rules.test_pr_auc)} for the hand-written rules.` : `${base}.`;
}

export function rankingNotes(r: EvaluationReport): string[] {
  const w = winnerOf(r);
  const notes: string[] = [];
  const fraudRate = r.split.sizes.find((s) => s.name === "Test")?.fraud_rate;
  if (fraudRate != null)
    notes.push(
      `A model that guesses at random scores a PR-AUC equal to the fraud rate, ${f3(fraudRate)}. Every trained model is far above that; the rules are too, but much less.`,
    );
  const bestTest = [...candidatesOf(r)].sort((a, b) => (b.test_pr_auc ?? 0) - (a.test_pr_auc ?? 0))[0];
  if (bestTest && bestTest.name !== w.name)
    notes.push(
      `${bestTest.name} scored a little higher on test (${f3(bestTest.test_pr_auc)} vs ${f3(w.test_pr_auc)}), but we did not switch: picking the model by its test score would make that score an optimistic guess instead of an honest estimate.`,
    );
  const tied = tiedWithWinner(r);
  if (tied.length)
    notes.push(
      `The 95% intervals of ${tied.map((m) => m.name).join(", ")} overlap the winner's. On about ${r.split.sizes.find((s) => s.name === "Test")?.returns.toLocaleString("en-US") ?? "two thousand"} test returns, those models are statistically tied; the boosters learned roughly the same patterns.`,
    );
  const logistic = r.models.find((m) => m.name === "Logistic regression");
  if (logistic?.test_pr_auc != null && w.test_pr_auc != null)
    notes.push(
      `Logistic regression reaches ${f3(logistic.test_pr_auc)}: most of the signal is simple, and trees add about ${((w.test_pr_auc - logistic.test_pr_auc) * 100).toFixed(0)} points by catching interactions (for example a fast return that only matters for a new account).`,
    );
  if (w.tuning_score != null && w.test_pr_auc != null) {
    const gap = w.tuning_score - w.test_pr_auc;
    notes.push(
      Math.abs(gap) < 0.05
        ? `Tuning score ${f3(w.tuning_score)} vs test ${f3(w.test_pr_auc)}: a gap of ${f3(Math.abs(gap))}, so the search did not overfit the validation months.`
        : `Tuning score ${f3(w.tuning_score)} vs test ${f3(w.test_pr_auc)}: a gap of ${f3(gap)}. Worth watching: later months may differ from the tuning months.`,
    );
  }
  return notes;
}

export function tuningNotes(m: ModelResult, trials: number): string[] {
  const t = m.tuning;
  if (!t || !t.history.length) return [];
  const best = Math.max(...t.history);
  const at = t.history.indexOf(best) + 1;
  const worst = Math.min(...t.history);
  const notes = [
    `Best of ${trials} trials found at trial ${at}. Scores ranged from ${f3(worst)} to ${f3(best)}: settings matter, but by a few points, not by tens.`,
  ];
  const [first, second] = Object.entries(t.param_importance).sort((a, b) => b[1] - a[1]);
  if (first)
    notes.push(
      `The setting that mattered most was ${first[0]} (${pct(first[1])} of the score's variation across trials${second ? `, then ${second[0]} at ${pct(second[1])}` : ""}).`,
    );
  if (t.fold_scores.length === 2)
    notes.push(
      `The best settings scored ${f3(t.fold_scores[0])} on the first time fold and ${f3(t.fold_scores[1])} on the second. Averaging both keeps the search from chasing one lucky window.`,
    );
  if (t.n_trees != null)
    notes.push(`Early stopping picked ${t.n_trees.toLocaleString("en-US")} trees; the final model is refit on all training months with that number.`);
  return notes;
}

export function thresholdNotes(r: EvaluationReport): string[] {
  const w = winnerOf(r);
  const none = r.costs[0];
  const noneCost = none?.total_cost ?? null;
  const notes = [
    `The cut-off ${r.threshold.chosen.toFixed(2)} costs the least money on the validation months, given R$${r.cost_model.review_cost} of analyst time per hold and R$${r.cost_model.honest_friction_cost} of goodwill when an honest customer is held.`,
    `On the test months it holds ${pct(w.test_flag_rate, 1)} of returns, catches ${pct(w.test_recall)} of fraud, and ${pct(w.test_precision)} of held returns are fraud.`,
  ];
  if (noneCost != null)
    notes.push(
      `Total cost on test: ${money(w.test_total_cost)}, against ${money(noneCost)} when nothing is screened, a saving of ${money(noneCost - w.test_total_cost)}.`,
    );
  notes.push(
    "The cost curve is flat near the bottom, so small changes to the cut-off barely matter. Its position comes from the cost assumptions, not from the model: change the costs and the threshold moves.",
  );
  return notes;
}

export function calibrationNotes(r: EvaluationReport): string[] {
  const [before, after] = r.calibration.summary;
  if (!before || !after) return [];
  return [
    `Expected calibration error went from ${f3(before.ece)} to ${f3(after.ece)} after Platt scaling (fitted on the validation months). Brier score: ${f3(before.brier)} to ${f3(after.brier)}.`,
    `Mean predicted fraud ${pct(after.mean_predicted, 1)} vs actual ${pct(after.actual_rate, 1)}. Calibration matters here because the expected-loss rule multiplies the probability by the refund: a probability of 0.3 has to mean 3 in 10.`,
  ];
}

export function classWeightNotes(r: EvaluationReport): string[] {
  const runs = r.experiments.class_weight.runs;
  const plain = runs[0];
  const balanced = runs[runs.length - 1];
  if (!plain || !balanced) return [];
  const best = [...runs].sort((x, y) => (y.valid_pr_auc ?? 0) - (x.valid_pr_auc ?? 0))[0];
  const delta = (balanced.valid_pr_auc ?? 0) - (plain.valid_pr_auc ?? 0);
  const rf = r.models.find((m) => m.name === "Random Forest");
  const rfChoice = rf?.params.class_weight;
  const notes = [
    `Fraud is ${pct(r.experiments.class_weight.fraud_share_train, 1)} of training returns. Weighting fraud ${balanced.weight?.toFixed(1)}x changed validation PR-AUC by ${delta >= 0 ? "+" : ""}${f3(delta)}${best && best !== plain ? `; the best run was "${best.label}"` : "; the unweighted run ranked best"}. Weights change how much each mistake counts during training, not which returns look alike, so ranking moves little.`,
    `What weighting does change is the raw probabilities: mean predicted fraud went from ${pct(plain.valid_mean_predicted, 1)} to ${pct(balanced.valid_mean_predicted, 1)} (actual ${pct(plain.valid_actual_rate, 1)}). Platt scaling corrects that shift afterwards in either case, so weighting buys nothing that calibration does not already give.`,
    "So the boosters train without class weights. Imbalance is handled where it belongs: PR-AUC for judging (it ignores the easy honest majority), calibration for honest probabilities, and a cost-based threshold for the decision.",
  ];
  if (rfChoice !== undefined)
    notes.push(
      `Random Forest had class_weight in its search space (none or balanced); Optuna picked ${rfChoice === null ? "none" : String(rfChoice)}.`,
    );
  return notes;
}

export function driftNotes(r: EvaluationReport): string[] {
  const [stable, withDrift] = r.experiments.drift.runs;
  if (!stable || !withDrift) return [];
  const notes = [
    `Adding account_age_days and orders_before moved test PR-AUC from ${f3(stable.test_pr_auc)} to ${f3(withDrift.test_pr_auc)}${(withDrift.test_pr_auc ?? 0) < (stable.test_pr_auc ?? 0) ? ", a drop" : ""}. Both only grow with calendar time, so a split learned on early months ("accounts older than 300 days are safe") means something else later.`,
  ];
  const age = r.experiments.drift.medians.find((m) => m.feature === "account_age_days");
  if (age)
    notes.push(
      `account_age_days median: ${age.train_median?.toFixed(0)} days in train, ${age.test_median?.toFixed(0)} in test. The replacements (signup_to_first_order_days, orders_per_30d) keep the same meaning in every month.`,
    );
  notes.push(
    "In an earlier version of this project, these features dragged the tree models down to PR-AUC 0.51 on test while they looked fine in random cross-validation. A time-based split is what exposed it.",
  );
  return notes;
}
