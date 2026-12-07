import { describe, expect, it } from "vitest";
import type { EvaluationReport, ModelResult } from "../api/types";
import { classWeightNotes, driftNotes, leadSentence, rankingNotes, tiedWithWinner, tuningNotes, winnerOf } from "./modelNotes";

function model(name: string, role: ModelResult["role"], pr: number, lo: number, hi: number, tuning: number | null): ModelResult {
  return {
    name,
    role,
    tuning_score: tuning,
    valid_pr_auc: pr,
    test_pr_auc: pr,
    test_pr_auc_low: lo,
    test_pr_auc_high: hi,
    test_roc_auc: 0.9,
    test_recall_at_80_precision: 0.4,
    test_precision_top_5pct: 0.8,
    threshold: 0.2,
    test_precision: 0.55,
    test_recall: 0.82,
    test_flag_rate: 0.17,
    test_total_cost: 11000,
    pr_curve: [],
    params: role === "reference" ? {} : { class_weight: null },
    tuning: role === "reference" ? null : { history: [0.7, 0.72, 0.71], fold_scores: [0.7, 0.74], param_importance: { depth: 0.6, rsm: 0.4 }, n_trees: 800 },
  };
}

export const REPORT = {
  winner: "CatBoost",
  n_trials: 3,
  split: { sizes: [{ name: "Test", returns: 2070, fraud_rate: 0.115 }] },
  models: [
    model("Rule baseline", "reference", 0.357, 0.31, 0.41, null),
    model("Logistic regression", "reference", 0.618, 0.55, 0.68, null),
    { ...model("Random Forest", "candidate", 0.58, 0.52, 0.62, 0.7), params: { class_weight: null } },
    model("LightGBM", "candidate", 0.706, 0.64, 0.76, 0.713),
    model("CatBoost", "winner", 0.7, 0.63, 0.76, 0.721),
  ],
  experiments: {
    class_weight: {
      fraud_share_train: 0.113,
      runs: [
        { label: "No weight (1x)", weight: 1, valid_pr_auc: 0.722, valid_ece: 0.018, valid_mean_predicted: 0.089, valid_actual_rate: 0.106 },
        { label: "Balanced (7.9x)", weight: 7.9, valid_pr_auc: 0.711, valid_ece: 0.04, valid_mean_predicted: 0.146, valid_actual_rate: 0.106 },
      ],
    },
    drift: {
      runs: [
        { label: "Stable", valid_pr_auc: 0.722, test_pr_auc: 0.687, valid_ece: 0, valid_mean_predicted: 0, valid_actual_rate: 0 },
        { label: "Plus", valid_pr_auc: 0.645, test_pr_auc: 0.617, valid_ece: 0, valid_mean_predicted: 0, valid_actual_rate: 0 },
      ],
      medians: [{ feature: "account_age_days", drifting: true, train_median: 305, valid_median: 472, test_median: 557 }],
    },
  },
} as unknown as EvaluationReport;

describe("model notes", () => {
  it("finds the winner and builds the lead from its numbers", () => {
    expect(winnerOf(REPORT).name).toBe("CatBoost");
    expect(leadSentence(REPORT)).toBe(
      "CatBoost won the race on the validation months (tuning PR-AUC 0.721) and scored 0.700 on the untouched test months, against 0.357 for the hand-written rules.",
    );
  });

  it("says when another model scored higher on test, and why we did not switch", () => {
    const notes = rankingNotes(REPORT).join(" ");
    expect(notes).toContain("LightGBM scored a little higher on test (0.706 vs 0.700)");
    expect(notes).toContain("did not switch");
  });

  it("treats overlapping intervals as a tie, and leaves out the ones that do not overlap", () => {
    expect(tiedWithWinner(REPORT).map((m) => m.name)).toEqual(["LightGBM"]);
  });

  it("explains tuning from the trial history", () => {
    const notes = tuningNotes(REPORT.models[4]!, 3).join(" ");
    expect(notes).toContain("Best of 3 trials found at trial 2");
    expect(notes).toContain("depth (60%");
    expect(notes).toContain("800 trees");
  });

  it("reports the class weight and drift experiments with signs", () => {
    expect(classWeightNotes(REPORT).join(" ")).toContain("changed validation PR-AUC by -0.011");
    expect(classWeightNotes(REPORT).join(" ")).toContain("Optuna picked none");
    expect(driftNotes(REPORT)[0]).toContain("from 0.687 to 0.617, a drop");
  });
});
