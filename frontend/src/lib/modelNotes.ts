// Helpers for the model performance page: formatting and lookups on the training
// run's evaluation report.
import type { EvaluationReport, ModelResult } from "../api/types";

export const f3 = (v: number | null | undefined) => (v == null ? "n/a" : v.toFixed(3));
export const pct = (v: number | null | undefined, digits = 0) => (v == null ? "n/a" : `${(v * 100).toFixed(digits)}%`);
export const money = (v: number | null | undefined) => (v == null ? "n/a" : `R$${Math.round(v).toLocaleString("en-US")}`);

export function winnerOf(r: EvaluationReport): ModelResult {
  const w = r.models.find((m) => m.role === "winner") ?? r.models[r.models.length - 1];
  if (!w) throw new Error("The evaluation report lists no models.");
  return w;
}

export const candidatesOf = (r: EvaluationReport) => r.models.filter((m) => m.role !== "reference");
export const ruleOf = (r: EvaluationReport) => r.models.find((m) => m.name === "Rule baseline");

/** Whether a model's test PR-AUC interval overlaps the production model's. */
export function overlapsProduction(r: EvaluationReport, m: ModelResult): boolean {
  const w = winnerOf(r);
  if (m.name === w.name) return false;
  const [lo, hi, mlo, mhi] = [w.test_pr_auc_low, w.test_pr_auc_high, m.test_pr_auc_low, m.test_pr_auc_high];
  if (lo == null || hi == null || mlo == null || mhi == null) return false;
  return mhi >= lo && mlo <= hi;
}

/** Trial number (from 1) where the search found its best score. */
export function bestTrial(history: number[]): number | null {
  if (!history.length) return null;
  return history.indexOf(Math.max(...history)) + 1;
}

/** A feature whose test median moved more than `limit` (relative) from train is flagged. */
export function driftStatus(train: number | null, test: number | null, limit = 0.25): "stable" | "drift" | "n/a" {
  if (train == null || test == null) return "n/a";
  const base = Math.max(Math.abs(train), 1);
  return Math.abs(test - train) / base > limit ? "drift" : "stable";
}
