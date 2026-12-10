import { describe, expect, it } from "vitest";
import type { HoldoutMetrics, RetrainRun } from "../api/types";
import { changeSentence, decisionValue, effectOf, headline } from "./retrainStory";

function metrics(over: Partial<HoldoutMetrics>): HoldoutMetrics {
  return {
    pr_auc: 0.7,
    roc_auc: 0.9,
    recall_at_80_precision: 0.4,
    precision: 0.5,
    recall: 0.5,
    hold_rate: 0.1,
    total_cost: 1000,
    fraud_refunds_lost: 600,
    threshold: 0.2,
    ...over,
  };
}

function run(outcome: RetrainRun["outcome"], champ: Partial<HoldoutMetrics>, chal: Partial<HoldoutMetrics>, failed: ("cost" | "pr_auc")[] = []): RetrainRun {
  return {
    id: 1,
    started_at: "2026-12-09T10:00:00",
    finished_at: "2026-12-09T10:01:00",
    outcome,
    checks: (["pr_auc", "cost"] as const).map((name) => ({ name, passed: !failed.includes(name), detail: "" })),
    champion: { version: "a", family: "xgboost", trained_at: null, metrics: metrics(champ) },
    challenger: { version: "b", family: "xgboost", trained_at: null, metrics: metrics(chal) },
    holdout_from: "2018-06-01",
    data_end: "2018-08-31",
    rows: {
      train: { rows: 1000, fraud: 100, analyst: 50 },
      calibration: { rows: 200, fraud: 20, analyst: 5 },
      holdout: { rows: 500, fraud: 40, analyst: 10 },
    },
    analyst_labels: 65,
    new_analyst_labels: 25,
    label_conflicts: 3,
    labels_through: null,
  };
}

describe("effectOf", () => {
  it("uses stored counts when the run has them", () => {
    const e = effectOf(metrics({ fraud_caught: 21, fraud_missed: 19, false_alarms: 30, held: 51 }), { rows: 500, fraud: 40 });
    expect(e).toMatchObject({ caught: 21, missed: 19, falseAlarms: 30, held: 51 });
  });
  it("rebuilds counts for older runs from recall and hold rate", () => {
    const e = effectOf(metrics({ recall: 0.5, hold_rate: 0.1 }), { rows: 500, fraud: 40 });
    expect(e).toMatchObject({ caught: 20, missed: 20, held: 50, falseAlarms: 30 });
  });
});

describe("sentences", () => {
  it("says 'but' when more fraud is caught at a higher cost", () => {
    const r = run("kept", { fraud_caught: 20, total_cost: 1000 }, { fraud_caught: 24, total_cost: 1285 }, ["cost"]);
    expect(headline(r)).toBe(
      "The new model caught 4 more frauds but cost R$285 more. We kept the old model because it would cost more money.",
    );
    expect(decisionValue(r)).toBe(285);
  });
  it("says 'and' when both get better, and reports the saving", () => {
    const r = run("promoted", { fraud_caught: 20, total_cost: 1000 }, { fraud_caught: 21, total_cost: 880 });
    expect(headline(r)).toBe("The new model caught 1 more fraud and cost R$120 less, so it replaced the old model.");
    expect(decisionValue(r)).toBe(120);
  });
  it("handles no change", () => {
    const s = changeSentence(effectOf(metrics({ fraud_caught: 5 }), { rows: 1, fraud: 5 }), effectOf(metrics({ fraud_caught: 5 }), { rows: 1, fraud: 5 }));
    expect(s).toBe("The new model caught the same number of frauds and cost about the same");
  });
  it("names both failed checks", () => {
    const r = run("kept", { fraud_caught: 20 }, { fraud_caught: 18, total_cost: 1100 }, ["pr_auc", "cost"]);
    expect(headline(r)).toContain("because it was worse at putting fraud at the top of the list and it would cost more money");
  });
});
