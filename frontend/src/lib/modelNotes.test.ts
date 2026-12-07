import { describe, expect, it } from "vitest";
import type { EvaluationReport, ModelResult } from "../api/types";
import { bestTrial, driftStatus, overlapsProduction, winnerOf } from "./modelNotes";

function model(name: string, role: ModelResult["role"], lo: number, hi: number): ModelResult {
  return { name, role, test_pr_auc_low: lo, test_pr_auc_high: hi } as ModelResult;
}

const REPORT = {
  models: [
    model("Rule baseline", "reference", 0.31, 0.41),
    model("Random Forest", "candidate", 0.52, 0.62),
    model("LightGBM", "candidate", 0.64, 0.76),
    model("CatBoost", "winner", 0.63, 0.76),
  ],
} as unknown as EvaluationReport;

describe("model report helpers", () => {
  it("finds the production model", () => {
    expect(winnerOf(REPORT).name).toBe("CatBoost");
  });

  it("flags candidates whose interval overlaps production", () => {
    const [rules, rf, lgbm, cat] = REPORT.models;
    expect(overlapsProduction(REPORT, lgbm!)).toBe(true);
    expect(overlapsProduction(REPORT, rf!)).toBe(false);
    expect(overlapsProduction(REPORT, rules!)).toBe(false);
    expect(overlapsProduction(REPORT, cat!)).toBe(false);
  });

  it("finds the best trial", () => {
    expect(bestTrial([0.7, 0.72, 0.71])).toBe(2);
    expect(bestTrial([])).toBeNull();
  });

  it("flags features whose median moved", () => {
    expect(driftStatus(305, 557)).toBe("drift");
    expect(driftStatus(117, 103.5)).toBe("stable");
    expect(driftStatus(1, 0.8)).toBe("stable");
    expect(driftStatus(null, 3)).toBe("n/a");
  });
});
