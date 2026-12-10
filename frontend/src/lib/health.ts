// Words and tones for the System health page, kept apart from the page so they can be tested.
import type { DriftStatus, HealthStatus, PsiStatus } from "../api/types";

export const HEALTH_WORDS: Record<HealthStatus, string> = {
  healthy: "Healthy",
  warning: "Needs a look",
  problem: "Problem",
  idle: "No traffic yet",
};

export const DRIFT_WORDS: Record<DriftStatus, string> = {
  stable: "Stable",
  watch: "Worth watching",
  drift: "Drift",
  not_enough_data: "Not enough data",
};

export const PSI_WORDS: Record<PsiStatus, string> = { stable: "Stable", watch: "Watch", drift: "Drift" };

export type Tone = "good" | "warn" | "bad" | "neutral";

export function healthTone(status: HealthStatus): Tone {
  return status === "healthy" ? "good" : status === "warning" ? "warn" : status === "problem" ? "bad" : "neutral";
}

export function driftTone(status: DriftStatus | PsiStatus): Tone {
  return status === "stable" ? "good" : status === "watch" ? "warn" : status === "drift" ? "bad" : "neutral";
}

/** 73.4 -> "73 ms", 1840 -> "1.8 s", null -> "n/a". */
export function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "n/a";
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`;
}

/** "/api/v1/customers/{customer_id}" -> "/customers/{customer_id}" (the prefix is the same everywhere). */
export function shortRoute(route: string): string {
  return route.startsWith("/api/v1") ? route.slice("/api/v1".length) || "/" : route;
}

/** A PSI as a bar width: 0.5 and above fills the bar (anything past "drift" is clearly drift). */
export function psiWidth(psi: number): number {
  return Math.max(2, Math.min(100, (psi / 0.5) * 100));
}

/** Rounded DOWN to 3 decimals, so 0.2498 shows as 0.249 ("watch") and never as 0.250 ("drift"). */
export function formatPsi(psi: number): string {
  return (Math.floor(psi * 1000) / 1000).toFixed(3);
}
