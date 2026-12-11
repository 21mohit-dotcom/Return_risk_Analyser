// System health: is the API working, and is the model still seeing the same kind of returns?
// Reads GET /monitoring/api (refreshed every 15 s) and GET /monitoring/drift.
// Engineers who want long history use Prometheus and Grafana (see docs/learning/phase-6-monitoring.md).
import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useApiHealth, useDrift, useRefreshDrift } from "../api/hooks";
import type { ApiHealth, DriftPeriod, DriftReport, FeatureDrift } from "../api/types";
import { ErrorState } from "../components/states";
import { row, td, tdNum, th, thNum } from "../components/table";
import { Button, PageHeader, Panel, Select } from "../components/ui";
import { CHART } from "../lib/chart";
import { cx } from "../lib/cx";
import { formatCount, formatDate, formatDateTime, formatPercent, parseUtc } from "../lib/format";
import {
  DRIFT_WORDS,
  driftTone,
  formatMs,
  formatPsi,
  HEALTH_WORDS,
  healthTone,
  PSI_WORDS,
  psiWidth,
  shortRoute,
  type Tone,
} from "../lib/health";

const REFERENCE = "#b4b4ac";
const TONE: Record<Tone, string> = {
  good: "border-low/25 bg-low-soft text-low",
  warn: "border-medium/25 bg-medium-soft text-medium",
  bad: "border-high/25 bg-high-soft text-high",
  neutral: "border-line-strong bg-sunken text-ink-2",
};

function StatusBadge({ tone, children }: { tone: Tone; children: string }) {
  return <span className={cx("rounded-[3px] border px-1.5 py-px text-[11px] font-medium whitespace-nowrap", TONE[tone])}>{children}</span>;
}

export function MonitoringPage() {
  const [windowMinutes, setWindowMinutes] = useState(15);
  return (
    <>
      <PageHeader title="System health">
        <label className="flex items-center gap-2 text-[13px] text-muted">
          API numbers for the last
          <Select value={windowMinutes} onChange={(e) => setWindowMinutes(Number(e.target.value))} aria-label="Time window">
            <option value={5}>5 minutes</option>
            <option value={15}>15 minutes</option>
            <option value={60}>60 minutes</option>
          </Select>
        </label>
      </PageHeader>
      <div className="space-y-8">
        <ApiSection windowMinutes={windowMinutes} />
        <DriftSection />
      </div>
    </>
  );
}

// --------------------------------------------------------------------------------------
// Part 1: the API
// --------------------------------------------------------------------------------------

function ApiSection({ windowMinutes }: { windowMinutes: number }) {
  const q = useApiHealth(windowMinutes);
  return (
    <section aria-labelledby="api-heading" className="space-y-4">
      <h2 id="api-heading" className="text-[15px] font-semibold">
        Is the API working?
      </h2>
      {q.isPending ? (
        <div className="space-y-4" aria-busy="true">
          <div className="skeleton h-28 w-full" />
          <div className="skeleton h-[240px] w-full" />
        </div>
      ) : q.isError ? (
        <Panel>
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        </Panel>
      ) : (
        <ApiBody h={q.data} />
      )}
    </section>
  );
}

function ApiBody({ h }: { h: ApiHealth }) {
  const errorShare = h.requests ? h.errors / h.requests : 0;
  return (
    <>
      <Panel className="p-5">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
          <StatusBadge tone={healthTone(h.status)}>{HEALTH_WORDS[h.status]}</StatusBadge>
          <span>
            Last {h.window_minutes} minutes · counting since the API started at {formatDateTime(h.process_started_at)}
          </span>
        </div>
        <ul className="mt-2 space-y-1 text-[15px] leading-snug">
          {h.findings.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
        <dl className="mt-5 flex flex-wrap gap-x-12 gap-y-4 border-t border-line pt-4">
          <Stat label="Requests" value={formatCount(h.requests)} sub={`${(h.requests / h.window_minutes).toFixed(1)} a minute`} />
          <Stat
            label="Server errors"
            value={formatCount(h.errors)}
            sub={h.requests ? `${formatPercent(errorShare, 1)} of requests` : "none"}
            tone={h.errors ? (errorShare >= 0.05 ? "bad" : "warn") : undefined}
          />
          <Stat label="Refused: too many" value={formatCount(h.rate_limited)} sub="rate limit (429)" tone={h.rate_limited ? "warn" : undefined} />
          <Stat label="Caller mistakes" value={formatCount(h.client_errors)} sub="not logged in, not found, bad input" />
          <Stat label="Typical response" value={formatMs(h.p50_ms)} sub="half of requests are faster" />
          <Stat label="Slow end (p95)" value={formatMs(h.p95_ms)} sub="95 of 100 requests are faster" />
        </dl>
      </Panel>

      <div className="grid gap-6 xl:grid-cols-[3fr_2fr]">
        <Panel className="p-5">
          <h3 className="font-medium">Requests per minute, last hour</h3>
          <p className="mt-0.5 text-xs text-muted">Red: requests that failed with a server error.</p>
          <div className="mt-3 h-[220px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={h.per_minute.map((p) => ({ ...p, ok: p.requests - p.errors, label: minuteLabel(p.minute) }))} margin={{ top: 4, right: 4, bottom: 0, left: -18 }}>
                <CartesianGrid vertical={false} stroke={CHART.line} />
                <XAxis dataKey="label" tick={CHART.tick} tickLine={false} axisLine={{ stroke: CHART.line }} interval={9} />
                <YAxis tick={CHART.tick} tickLine={false} axisLine={false} allowDecimals={false} />
                <Tooltip contentStyle={CHART.tooltip} cursor={{ fill: "#00000008" }} formatter={(v, name) => [formatCount(Number(v)), name === "ok" ? "Answered" : "Server errors"]} />
                <Bar dataKey="ok" stackId="a" fill={CHART.accent} isAnimationActive={false} />
                <Bar dataKey="errors" stackId="a" fill={CHART.high} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
        <Panel className="p-5">
          <h3 className="font-medium">Real-time scoring, last 24 hours</h3>
          <p className="mt-0.5 text-xs text-muted">From the database, so it survives a restart. Dry runs are not saved, so not counted.</p>
          <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-4">
            <Stat label="Returns scored and saved" value={formatCount(h.scoring.saved_scores)} />
            <Stat label="Held for review" value={formatPercent(h.scoring.high_share, 1)} sub="high band" />
            <Stat label="Scoring time, typical" value={formatMs(h.scoring.p50_ms)} />
            <Stat label="Scoring time, p95" value={formatMs(h.scoring.p95_ms)} sub="target: under 100 ms" tone={h.scoring.p95_ms !== null && h.scoring.p95_ms > 100 ? "warn" : undefined} />
            <Stat
              label="Scored by backup rules"
              value={formatCount(h.scoring.rules_fallback)}
              sub={h.scorer === "model" ? "the model is loaded" : "no model file: rules are scoring"}
              tone={h.scoring.rules_fallback || h.scorer === "rules" ? "warn" : undefined}
            />
          </dl>
          <p className="mt-4 font-mono text-[11px] text-muted">{h.model_version}</p>
        </Panel>
      </div>

      <Panel>
        <div className="px-5 pt-4 pb-2">
          <h3 className="font-medium">Busiest endpoints</h3>
          <p className="mt-0.5 text-xs text-muted">Last {h.window_minutes} minutes. Health checks and the metrics page are not counted.</p>
        </div>
        {h.endpoints.length === 0 ? (
          <p className="px-5 pb-5 text-[13px] text-muted">No requests yet in this window.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-[13px]">
              <thead className="border-y border-line bg-sunken/60">
                <tr>
                  <th className={th}>Endpoint</th>
                  <th className={thNum}>Requests</th>
                  <th className={thNum}>Server errors</th>
                  <th className={thNum}>Refused (429)</th>
                  <th className={thNum}>p95 time</th>
                </tr>
              </thead>
              <tbody>
                {h.endpoints.map((e) => (
                  <tr key={`${e.method} ${e.route}`} className={row}>
                    <td className={cx(td, "font-mono text-xs")}>
                      <span className="mr-2 text-muted">{e.method}</span>
                      {shortRoute(e.route)}
                    </td>
                    <td className={tdNum}>{formatCount(e.requests)}</td>
                    <td className={cx(tdNum, e.errors ? "text-high" : "text-muted")}>{formatCount(e.errors)}</td>
                    <td className={cx(tdNum, e.rate_limited ? "text-medium" : "text-muted")}>{formatCount(e.rate_limited)}</td>
                    <td className={tdNum}>{formatMs(e.p95_ms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </>
  );
}

function minuteLabel(iso: string): string {
  const d = parseUtc(iso);
  return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
}

function Stat({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: Tone }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={cx("num mt-1 text-[22px] leading-none font-semibold", tone === "bad" ? "text-high" : tone === "warn" ? "text-medium" : "text-ink")}>{value}</dd>
      {sub && <dd className="mt-1 text-[11px] text-muted">{sub}</dd>}
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Part 2: drift
// --------------------------------------------------------------------------------------

function DriftSection() {
  const q = useDrift();
  const refresh = useRefreshDrift();
  return (
    <section aria-labelledby="drift-heading" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="drift-heading" className="text-[15px] font-semibold">
            Is the model still seeing the same kind of returns?
          </h2>
          <p className="mt-0.5 max-w-[760px] text-[13px] text-muted">
            A model learns from past returns. If new returns look different, its scores can quietly get worse long before anyone has
            fraud labels to prove it. This compares the latest returns with the period the model started on.
          </p>
        </div>
        <Button onClick={() => refresh.mutate()} disabled={refresh.isPending}>
          <RefreshCw size={14} strokeWidth={1.75} aria-hidden="true" className={refresh.isPending ? "animate-spin" : undefined} />
          Check now
        </Button>
      </div>
      {q.isPending ? (
        <div className="space-y-4" aria-busy="true">
          <div className="skeleton h-28 w-full" />
          <div className="skeleton h-[300px] w-full" />
        </div>
      ) : q.isError ? (
        <Panel>
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        </Panel>
      ) : (
        <DriftBody d={q.data} />
      )}
    </section>
  );
}

function DriftBody({ d }: { d: DriftReport }) {
  const [showAll, setShowAll] = useState(false);
  const features = showAll ? d.features : d.features.slice(0, 8);
  return (
    <>
      <Panel className="p-5">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
          <StatusBadge tone={driftTone(d.status)}>{DRIFT_WORDS[d.status]}</StatusBadge>
          <span>Checked {formatDateTime(d.checked_at)}</span>
        </div>
        <p className="mt-2 max-w-[860px] text-[18px] leading-snug font-medium">{d.summary}</p>
        {(d.reference || d.current) && (
          <dl className="mt-5 grid gap-6 border-t border-line pt-4 md:grid-cols-2">
            {d.reference && <PeriodBox title="Reference: when the model started" p={d.reference} swatch={REFERENCE} />}
            {d.current && <PeriodBox title="Now: the latest returns" p={d.current} swatch={CHART.accent} />}
          </dl>
        )}
      </Panel>

      {d.score_bins.length > 0 && (
        <div className="grid gap-6 xl:grid-cols-[2fr_3fr]">
          <Panel className="p-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="font-medium">Risk scores, then and now</h3>
                <p className="mt-0.5 text-xs text-muted">Share of returns in each score range.</p>
              </div>
              {d.score_status && d.score_psi !== null && (
                <span className="text-right text-xs text-muted">
                  <StatusBadge tone={driftTone(d.score_status)}>{PSI_WORDS[d.score_status]}</StatusBadge>
                  <span className="num mt-1 block">PSI {formatPsi(d.score_psi)}</span>
                </span>
              )}
            </div>
            <div className="mt-3 h-[240px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={d.score_bins} margin={{ top: 4, right: 4, bottom: 0, left: -14 }} barGap={1}>
                  <CartesianGrid vertical={false} stroke={CHART.line} />
                  <XAxis dataKey="label" tick={CHART.tick} tickLine={false} axisLine={{ stroke: CHART.line }} />
                  <YAxis tick={CHART.tick} tickLine={false} axisLine={false} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} />
                  <Tooltip contentStyle={CHART.tooltip} cursor={{ fill: "#00000008" }} formatter={(v) => formatPercent(Number(v), 1)} />
                  <Legend iconType="square" iconSize={9} wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="reference_share" name="Reference" fill={REFERENCE} isAnimationActive={false} />
                  <Bar dataKey="current_share" name="Now" fill={CHART.accent} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Panel>
          <Panel>
            <div className="px-5 pt-4 pb-2">
              <h3 className="font-medium">Inputs that changed the most</h3>
              <p className="mt-0.5 text-xs text-muted">
                Every input the model uses, measured with PSI. Under {d.thresholds.watch} is stable, {d.thresholds.watch} to {d.thresholds.drift} worth watching,
                above {d.thresholds.drift} drift.
              </p>
            </div>
            <FeatureTable features={features} />
            {d.features.length > 8 && (
              <div className="border-t border-line px-5 py-2.5">
                <button type="button" className="text-[13px] font-medium text-accent hover:text-accent-hover" onClick={() => setShowAll((s) => !s)}>
                  {showAll ? "Show the top 8" : `Show all ${d.features.length} inputs`}
                </button>
              </div>
            )}
          </Panel>
        </div>
      )}

      <Panel className="px-5 py-4">
        <h3 className="font-medium">How to read this</h3>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-[13px] text-ink-2">
          {d.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
          <li>
            Drift is not always bad news: a sale, a new product line or a fraud ring all shift the inputs. It means "look at this",
            and if the model's results on reviewed returns also drop, retrain it (Retraining page).
          </li>
        </ul>
      </Panel>
    </>
  );
}

function PeriodBox({ title, p, swatch }: { title: string; p: DriftPeriod; swatch: string }) {
  return (
    <div>
      <dt className="flex items-center gap-1.5 text-xs text-muted">
        <span className="inline-block h-2.5 w-2.5 rounded-[2px]" style={{ background: swatch }} aria-hidden="true" />
        {title}
      </dt>
      <dd className="mt-1 text-[13px]">
        {formatDate(p.start)} to {formatDate(p.end)} · <span className="num">{formatCount(p.returns)}</span> returns
      </dd>
      <dd className="mt-0.5 text-[13px] text-muted">
        Average score <span className="num text-ink">{p.avg_score ?? "n/a"}</span> · held for review{" "}
        <span className="num text-ink">{formatPercent(p.high_share, 1)}</span>
      </dd>
    </div>
  );
}

function FeatureTable({ features }: { features: FeatureDrift[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[13px]">
        <thead className="border-y border-line bg-sunken/60">
          <tr>
            <th className={th}>Input</th>
            <th className={th}>Then</th>
            <th className={th}>Now</th>
            <th className={cx(th, "w-[180px]")}>Change (PSI)</th>
            <th className={thNum}>Status</th>
          </tr>
        </thead>
        <tbody>
          {features.map((f) => (
            <tr key={f.name} className={row}>
              <td className={td}>{f.label}</td>
              <td className={cx(td, "num whitespace-nowrap text-muted")}>{f.reference}</td>
              <td className={cx(td, "num whitespace-nowrap")}>{f.current}</td>
              <td className={td}>
                <div className="flex items-center gap-2">
                  <div className="h-1.5 flex-1 rounded-full bg-sunken">
                    <div
                      className={cx("h-full rounded-full", f.status === "drift" ? "bg-high" : f.status === "watch" ? "bg-medium" : "bg-accent")}
                      style={{ width: `${psiWidth(f.psi)}%` }}
                    />
                  </div>
                  <span className="num w-[4.5ch] text-right text-xs text-muted">{formatPsi(f.psi)}</span>
                </div>
              </td>
              <td className={cx(tdNum, "text-left")}>
                <StatusBadge tone={driftTone(f.status)}>{PSI_WORDS[f.status]}</StatusBadge>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
