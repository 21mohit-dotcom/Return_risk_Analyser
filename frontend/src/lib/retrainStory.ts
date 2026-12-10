// Turns a retraining run (old model vs new model on the same test returns) into
// plain counts and one-line sentences for the Retraining results page.
import type { HoldoutMetrics, RetrainRun } from "../api/types";
import { money } from "./modelNotes";

export interface Effect {
  caught: number;
  missed: number;
  falseAlarms: number;
  held: number;
  lost: number;
  cost: number;
  prAuc: number | null;
}

/** Counts for one model. Runs recorded before the counts were stored get them
 * rebuilt from recall and hold rate (exact up to rounding). */
export function effectOf(m: HoldoutMetrics, holdout: { rows: number; fraud: number }): Effect {
  const caught = m.fraud_caught ?? Math.round(m.recall * holdout.fraud);
  const held = m.held ?? Math.round(m.hold_rate * holdout.rows);
  return {
    caught,
    missed: m.fraud_missed ?? holdout.fraud - caught,
    falseAlarms: m.false_alarms ?? Math.max(0, held - caught),
    held,
    lost: m.fraud_refunds_lost,
    cost: m.total_cost,
    prAuc: m.pr_auc,
  };
}

export function effectsOf(run: RetrainRun) {
  return {
    before: effectOf(run.champion.metrics, run.rows.holdout),
    after: effectOf(run.challenger.metrics, run.rows.holdout),
  };
}

const plural = (n: number, one: string, many: string) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

/** Under R$1 of difference counts as "the same": the costs are sums of refunds. */
const SAME_MONEY = 1;

export function fraudPhrase(diff: number): string {
  if (diff > 0) return `caught ${plural(diff, "more fraud", "more frauds")}`;
  if (diff < 0) return `caught ${plural(-diff, "fewer fraud", "fewer frauds")}`;
  return "caught the same number of frauds";
}

export function costPhrase(diff: number): string {
  if (diff >= SAME_MONEY) return `cost ${money(diff)} more`;
  if (diff <= -SAME_MONEY) return `cost ${money(-diff)} less`;
  return "cost about the same";
}

/** "caught 4 more frauds but cost R$285 more": "but" when one is good and the other bad. */
export function changeSentence(before: Effect, after: Effect): string {
  const fraud = after.caught - before.caught;
  const cost = after.cost - before.cost;
  const fraudGood = Math.sign(fraud);
  const costGood = Math.abs(cost) < SAME_MONEY ? 0 : -Math.sign(cost);
  const joiner = fraudGood !== 0 && costGood !== 0 && fraudGood !== costGood ? "but" : "and";
  return `The new model ${fraudPhrase(fraud)} ${joiner} ${costPhrase(cost)}`;
}

const REASONS: Record<RetrainRun["checks"][number]["name"], string> = {
  cost: "it would cost more money",
  pr_auc: "it was worse at putting fraud at the top of the list",
};

/** The full headline: what changed, and what was done about it. */
export function headline(run: RetrainRun): string {
  const { before, after } = effectsOf(run);
  const change = changeSentence(before, after);
  if (run.outcome === "promoted") return `${change}, so it replaced the old model.`;
  if (run.outcome === "dry_run") return `${change}. This was a test run, so nothing was switched.`;
  const failed = run.checks.filter((c) => !c.passed).map((c) => REASONS[c.name]);
  const why = failed.length ? failed.join(" and ") : "it was not better";
  return `${change}. We kept the old model because ${why}.`;
}

/** The money effect of the decision itself, positive = good for the business.
 * Switching saves (old cost - new cost); keeping avoids (new cost - old cost). */
export function decisionValue(run: RetrainRun): number {
  const { before, after } = effectsOf(run);
  return run.outcome === "promoted" ? before.cost - after.cost : after.cost - before.cost;
}

export function outcomeText(o: RetrainRun["outcome"]): string {
  return o === "promoted" ? "New model switched in" : o === "kept" ? "Old model kept" : "Test run";
}
