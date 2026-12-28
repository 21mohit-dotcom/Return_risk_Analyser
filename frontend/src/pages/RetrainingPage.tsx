// Retraining results: what each retraining run changed, good or bad, in plain words.
// Reads GET /model/retraining (the same data as the Model page's Retraining tab,
// which keeps the technical metrics). Both analysts and admins see this page.
import { ArrowDown, ArrowUp, Check, ExternalLink, Minus, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useSearchParams } from "react-router";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useRetrainJobs, useRetraining, useStartRetrain } from "../api/hooks";
import type { RetrainingOverview, RetrainJob, RetrainRun } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { EmptyState, ErrorState } from "../components/states";
import { row, td, tdNum, th, thNum } from "../components/table";
import { Button, ButtonLink, PageHeader, Panel, Select } from "../components/ui";
import { CHART } from "../lib/chart";
import { cx } from "../lib/cx";
import { formatDate, formatDateTime } from "../lib/format";
import { f3, money } from "../lib/modelNotes";
import { decisionValue, type Effect, effectsOf, headline, outcomeText } from "../lib/retrainStory";

const OLD = "#b4b4ac";
const count = (n: number) => n.toLocaleString("en-US");

export function RetrainingPage() {
  const q = useRetraining();
  const [params, setParams] = useSearchParams();
  return (
    <>
      <PageHeader title="Retraining results">
        <ButtonLink to="/model?tab=retraining" variant="ghost">
          Technical metrics
        </ButtonLink>
      </PageHeader>
      {q.isPending ? (
        <div className="space-y-4" aria-busy="true">
          <div className="skeleton h-14 w-full" />
          <div className="skeleton h-[220px] w-full" />
          <div className="skeleton h-[320px] w-full" />
        </div>
      ) : q.isError ? (
        <Panel>
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        </Panel>
      ) : (
        <Results
          d={q.data}
          selected={Number(params.get("run")) || q.data.runs[0]?.id}
          onSelect={(id) => setParams(id === q.data.runs[0]?.id ? {} : { run: String(id) }, { replace: true })}
        />
      )}
    </>
  );
}

function Results({ d, selected, onSelect }: { d: RetrainingOverview; selected?: number; onSelect: (id: number) => void }) {
  const run = d.runs.find((r) => r.id === selected) ?? d.runs[0];
  return (
    <div className="space-y-6">
      <NextRun d={d} />
      <RetrainJobsPanel d={d} />
      {run ? (
        <>
          <RunResult run={run} isLatest={run.id === d.runs[0]?.id} />
          <div className="grid gap-6 xl:grid-cols-[3fr_2fr]">
            <BeforeAfter run={run} />
            <div className="space-y-6">
              <Rules run={run} d={d} />
              <LearnedFrom run={run} />
            </div>
          </div>
          {d.runs.length > 1 && <CostByRun runs={d.runs} />}
          <History runs={d.runs} selected={run.id} onSelect={onSelect} />
          <Terms />
        </>
      ) : (
        <Panel>
          <EmptyState title="No retraining runs yet">
            Results appear here after the first retraining run. A run can start once analysts have reviewed{" "}
            {d.policy.min_new_labels} returns since the last one.
          </EmptyState>
        </Panel>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Start a retraining run (live site: GitHub Actions does the work)
// --------------------------------------------------------------------------------------

const JOB_STATE: Record<string, { label: string; tone: string }> = {
  queued: { label: "Waiting to start", tone: "text-muted" },
  in_progress: { label: "Running", tone: "text-accent" },
  success: { label: "Finished", tone: "text-low" },
  failure: { label: "Failed", tone: "text-high" },
  cancelled: { label: "Cancelled", tone: "text-muted" },
};

function jobState(job: RetrainJob) {
  const key = job.status === "completed" ? (job.conclusion ?? "failure") : job.status;
  return JOB_STATE[key] ?? { label: key.replace("_", " "), tone: "text-muted" };
}

function RetrainJobsPanel({ d }: { d: RetrainingOverview }) {
  const { user } = useAuth();
  const q = useRetrainJobs();
  const start = useStartRetrain();
  const [mode, setMode] = useState<"promote" | "dry-run">("promote");
  if (!q.data?.enabled) return null; // local setup: retrain with docker compose instead
  const isAdmin = user?.role === "admin";
  const ready = d.labels.since_last_run >= d.policy.min_new_labels;
  const latest = q.data.jobs[0];
  return (
    <Panel className="px-5 py-4 text-[13px]">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-xl">
          <h2 className="font-medium">Retraining runs</h2>
          <p className="mt-1 text-xs leading-relaxed text-muted">
            A run trains a new model with the analyst reviews and swaps it in only if it catches fraud as well and costs
            no more. It takes about 10 minutes; the server then restarts with the result.
          </p>
        </div>
        {isAdmin && (
          <div className="flex items-center gap-2">
            <label className="sr-only" htmlFor="retrain-mode">
              Run mode
            </label>
            <Select id="retrain-mode" value={mode} onChange={(e) => setMode(e.target.value as "promote" | "dry-run")}>
              <option value="promote">Retrain and swap if better</option>
              <option value="dry-run">Compare only</option>
            </Select>
            <Button
              variant="primary"
              disabled={!ready || q.data.running || start.isPending}
              title={!ready ? `${d.policy.min_new_labels - d.labels.since_last_run} more reviews needed` : undefined}
              onClick={() => start.mutate(mode)}
            >
              {q.data.running ? "Run in progress" : start.isPending ? "Starting..." : "Run retraining"}
            </Button>
          </div>
        )}
      </div>
      {start.isError && (
        <p role="alert" className="mt-3 rounded-ui border border-high/30 bg-high-soft px-3 py-2 text-high">
          {start.error.message}
        </p>
      )}
      {latest && latest.status === "completed" && latest.conclusion === "success" && !q.data.running && (
        <p className="mt-3 text-xs text-muted">
          The last run finished. If it swapped the model, the new one is live a few minutes later.
        </p>
      )}
      {q.data.jobs.length > 0 && (
        <ul className="mt-3 divide-y divide-line border-t border-line">
          {q.data.jobs.map((job) => {
            const state = jobState(job);
            return (
              <li key={job.id} className="flex items-center justify-between gap-4 py-2">
                <span className={cx("font-medium", state.tone)}>{state.label}</span>
                <span className="num text-xs text-muted">{formatDateTime(job.started_at)}</span>
                <a
                  href={job.url}
                  target="_blank"
                  rel="noreferrer"
                  className="ml-auto inline-flex items-center gap-1 text-xs text-accent hover:underline"
                >
                  Log <ExternalLink size={12} aria-hidden />
                </a>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

// --------------------------------------------------------------------------------------
// Live model and progress toward the next run
// --------------------------------------------------------------------------------------

function NextRun({ d }: { d: RetrainingOverview }) {
  const need = d.policy.min_new_labels;
  const have = d.labels.since_last_run;
  const ready = have >= need;
  const live = d.live.source === "retraining" ? "retrained model" : d.live.source === "rules" ? "rule fallback (no model file)" : "original model";
  return (
    <Panel className="flex flex-wrap items-center gap-x-10 gap-y-3 px-5 py-4 text-[13px]">
      <div>
        <div className="text-xs text-muted">In use now</div>
        <div className="mt-0.5">
          <span className="font-medium">{live.charAt(0).toUpperCase() + live.slice(1)}</span>
          <span className="ml-2 font-mono text-xs text-muted">{d.live.version}</span>
        </div>
      </div>
      <div className="min-w-[260px] flex-1">
        <div className="flex justify-between text-xs text-muted">
          <span>Reviews collected for the next run</span>
          <span className="num">
            {count(Math.min(have, need))} of {count(need)}
          </span>
        </div>
        <div className="mt-1.5 h-1.5 rounded-full bg-sunken" role="progressbar" aria-valuemin={0} aria-valuemax={need} aria-valuenow={Math.min(have, need)} aria-label="Reviews collected for the next run">
          <div className="h-full rounded-full bg-accent" style={{ width: `${Math.min(100, (have / need) * 100)}%` }} />
        </div>
        <div className="mt-1 text-xs text-muted">
          {ready ? `Ready: ${count(have)} new reviews are waiting for the next run.` : `${count(need - have)} more analyst reviews needed.`}
        </div>
      </div>
      <div>
        <div className="text-xs text-muted">Analyst reviews used so far</div>
        <div className="num mt-0.5">
          {count(d.labels.total)} <span className="text-xs text-muted">({count(d.labels.fraud)} fraud, {count(d.labels.legit)} honest)</span>
        </div>
      </div>
    </Panel>
  );
}

// --------------------------------------------------------------------------------------
// The selected run: one sentence, then the two numbers that matter
// --------------------------------------------------------------------------------------

function OutcomeBadge({ outcome }: { outcome: RetrainRun["outcome"] }) {
  const tone =
    outcome === "promoted" ? "border-accent/30 bg-accent-soft text-accent" : outcome === "kept" ? "border-line-strong bg-sunken text-ink-2" : "border-line bg-surface text-muted";
  return <span className={cx("rounded-[3px] border px-1.5 py-px text-[11px] font-medium whitespace-nowrap", tone)}>{outcomeText(outcome)}</span>;
}

function RunResult({ run, isLatest }: { run: RetrainRun; isLatest: boolean }) {
  const { before, after } = effectsOf(run);
  const value = decisionValue(run);
  const fraud = after.caught - before.caught;
  const cost = after.cost - before.cost;
  return (
    <Panel className="p-5">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <span>
          {isLatest ? "Latest run" : "Run"} {run.id} · {formatDateTime(run.finished_at)}
        </span>
        <OutcomeBadge outcome={run.outcome} />
      </div>
      <p className="mt-2 max-w-[860px] text-[18px] leading-snug font-medium">{headline(run)}</p>
      <p className="mt-1.5 text-[13px] text-muted">
        Both models were tested on the same {count(run.rows.holdout.rows)} recent returns ({count(run.rows.holdout.fraud)} of them fraud), from{" "}
        {formatDate(run.holdout_from)} to {formatDate(run.data_end)}. Neither model was trained on these returns.
      </p>
      <dl className="mt-5 flex flex-wrap gap-x-12 gap-y-4 border-t border-line pt-4">
        <BigChange label="Frauds caught" value={fraud === 0 ? "No change" : `${fraud > 0 ? "+" : "−"}${count(Math.abs(fraud))}`} good={fraud === 0 ? null : fraud > 0} sub={`${count(before.caught)} → ${count(after.caught)} of ${count(run.rows.holdout.fraud)}`} />
        <BigChange label="Total cost" value={Math.abs(cost) < 1 ? "No change" : `${cost > 0 ? "+" : "−"}${money(Math.abs(cost))}`} good={Math.abs(cost) < 1 ? null : cost < 0} sub={`${money(before.cost)} → ${money(after.cost)}`} />
        <BigChange
          label={run.outcome === "promoted" ? "Saved by switching" : run.outcome === "kept" ? (value >= 0 ? "Extra cost avoided by keeping" : "Saving given up by keeping") : "Effect if switched"}
          value={money(Math.abs(value))}
          good={run.outcome === "dry_run" ? null : value >= 0}
          sub="on these test returns"
        />
      </dl>
    </Panel>
  );
}

function Verdict({ good }: { good: boolean | null }) {
  if (good === null)
    return (
      <span className="inline-flex items-center gap-0.5 text-[11px] text-muted">
        <Minus size={12} strokeWidth={2} aria-hidden="true" />
        Same
      </span>
    );
  return (
    <span className={cx("inline-flex items-center gap-0.5 text-[11px] font-medium", good ? "text-accent" : "text-high")}>
      {good ? <ArrowUp size={12} strokeWidth={2} aria-hidden="true" /> : <ArrowDown size={12} strokeWidth={2} aria-hidden="true" />}
      {good ? "Better" : "Worse"}
    </span>
  );
}

function BigChange({ label, value, sub, good }: { label: string; value: string; sub: string; good: boolean | null }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-1 flex items-baseline gap-2">
        <span className={cx("num text-[28px] leading-none font-semibold", good === null ? "text-ink" : good ? "text-accent" : "text-high")}>{value}</span>
        <Verdict good={good} />
      </dd>
      <dd className="num mt-1 text-[11px] text-muted">{sub}</dd>
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Old model vs new model, measure by measure
// --------------------------------------------------------------------------------------

interface Measure {
  label: string;
  note: string;
  pick: (e: Effect) => number | null;
  fmt: (v: number) => string;
  higherIsBetter: boolean;
}

const MEASURES: Measure[] = [
  { label: "Frauds caught", note: "Fraud returns the model held for review", pick: (e) => e.caught, fmt: count, higherIsBetter: true },
  { label: "Frauds missed", note: "Fraud returns refunded without a check", pick: (e) => e.missed, fmt: count, higherIsBetter: false },
  { label: "Honest customers held", note: "Genuine returns held by mistake", pick: (e) => e.falseAlarms, fmt: count, higherIsBetter: false },
  { label: "Money lost to missed fraud", note: "Refunds paid on fraud returns", pick: (e) => e.lost, fmt: money, higherIsBetter: false },
  { label: "Total cost", note: "Missed fraud + review time + upset honest customers", pick: (e) => e.cost, fmt: money, higherIsBetter: false },
  { label: "Ranking score (PR-AUC)", note: "How well fraud is put at the top of the list, 0 to 1", pick: (e) => e.prAuc, fmt: f3, higherIsBetter: true },
];

function BeforeAfter({ run }: { run: RetrainRun }) {
  const { before, after } = effectsOf(run);
  return (
    <Panel className="p-5">
      <h2 className="font-medium">Old model vs new model</h2>
      <p className="mt-0.5 text-xs text-muted">Same test returns, each model at its own hold threshold.</p>
      <div className="mt-3 flex gap-4 text-xs text-ink-2">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-[2px]" style={{ background: OLD }} aria-hidden="true" />
          Old model <span className="font-mono text-[10px] text-muted">{run.champion.version}</span>
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-[2px] bg-accent" aria-hidden="true" />
          New model <span className="font-mono text-[10px] text-muted">{run.challenger.version}</span>
        </span>
      </div>
      <ul className="mt-4 divide-y divide-line">
        {MEASURES.map((m) => {
          const a = m.pick(before);
          const b = m.pick(after);
          return (
            <li key={m.label} className="grid grid-cols-[minmax(150px,1fr)_minmax(160px,1.4fr)_88px] items-center gap-4 py-3">
              <div>
                <div className="text-[13px] font-medium">{m.label}</div>
                <div className="text-[11px] text-muted">{m.note}</div>
              </div>
              <PairBars a={a} b={b} fmt={m.fmt} />
              <div className="text-right">
                <ChangeCell a={a} b={b} fmt={m.fmt} higherIsBetter={m.higherIsBetter} money={m.fmt === money} />
              </div>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

function PairBars({ a, b, fmt }: { a: number | null; b: number | null; fmt: (v: number) => string }) {
  const max = Math.max(a ?? 0, b ?? 0) || 1;
  const bar = (v: number | null, color: string, who: string) => (
    <div className="flex items-center gap-2">
      <div className="h-2.5 flex-1 rounded-[2px] bg-sunken">
        <div className="h-full rounded-[2px]" style={{ width: `${v == null ? 0 : Math.max(1, (v / max) * 100)}%`, background: color }} />
      </div>
      <span className="num w-[72px] text-right text-xs" aria-label={`${who}: ${v == null ? "n/a" : fmt(v)}`}>
        {v == null ? "n/a" : fmt(v)}
      </span>
    </div>
  );
  return (
    <div className="space-y-1">
      {bar(a, OLD, "Old model")}
      {bar(b, CHART.accent, "New model")}
    </div>
  );
}

function ChangeCell({ a, b, fmt, higherIsBetter, money: isMoney }: { a: number | null; b: number | null; fmt: (v: number) => string; higherIsBetter: boolean; money: boolean }) {
  if (a == null || b == null) return <span className="text-xs text-muted">n/a</span>;
  const diff = b - a;
  const same = Math.abs(diff) < (isMoney ? 1 : fmt === f3 ? 0.0005 : 0.5);
  const good = same ? null : higherIsBetter ? diff > 0 : diff < 0;
  return (
    <div>
      <div className={cx("num text-[13px]", good === null ? "text-muted" : good ? "text-accent" : "text-high")}>{same ? "0" : `${diff > 0 ? "+" : "−"}${fmt(Math.abs(diff))}`}</div>
      <Verdict good={good} />
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Why it was switched in or kept
// --------------------------------------------------------------------------------------

function Rules({ run, d }: { run: RetrainRun; d: RetrainingOverview }) {
  const { before, after } = effectsOf(run);
  const rules: { name: RetrainRun["checks"][number]["name"]; title: string; detail: string }[] = [
    {
      name: "pr_auc",
      title: "Finds fraud at least as well",
      detail: `Ranking score ${f3(after.prAuc)} vs ${f3(before.prAuc)}. It may drop by ${d.policy.max_pr_auc_drop.toFixed(3)} at most.`,
    },
    {
      name: "cost",
      title: "Does not cost more money",
      detail: `Total cost ${money(after.cost)} vs ${money(before.cost)} on the test returns.`,
    },
  ];
  const title = run.outcome === "promoted" ? "Why it was switched in" : run.outcome === "kept" ? "Why the old model was kept" : "Switch rules (not applied: test run)";
  return (
    <Panel className="p-5">
      <h2 className="font-medium">{title}</h2>
      <p className="mt-0.5 text-xs text-muted">The new model goes live only if it passes both rules.</p>
      <ul className="mt-4 space-y-3">
        {rules.map((rule) => {
          const passed = run.checks.find((c) => c.name === rule.name)?.passed ?? false;
          return (
            <li key={rule.name} className="flex gap-3">
              <span
                className={cx(
                  "mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full",
                  passed ? "bg-accent-soft text-accent" : "bg-high-soft text-high",
                )}
                aria-hidden="true"
              >
                {passed ? <Check size={12} strokeWidth={2.5} /> : <X size={12} strokeWidth={2.5} />}
              </span>
              <div className="text-[13px]">
                <div className="font-medium">
                  {rule.title} <span className={cx("ml-1 text-[11px]", passed ? "text-accent" : "text-high")}>{passed ? "Passed" : "Failed"}</span>
                </div>
                <div className="text-xs text-muted">{rule.detail}</div>
              </div>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

function LearnedFrom({ run }: { run: RetrainRun }) {
  return (
    <Panel className="p-5 text-[13px]">
      <h2 className="font-medium">What the new model learned from</h2>
      <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-3">
        <Fact label="Past returns" value={count(run.rows.train.rows)} />
        <Fact label="Analyst reviews among them" value={count(run.rows.train.analyst)} />
        <Fact label="New reviews since the last run" value={count(run.new_analyst_labels)} />
        <Fact label="Reviews that corrected the warehouse result" value={count(run.label_conflicts)} />
      </dl>
      <p className="mt-3 text-xs text-muted">
        Same model type and settings as the old model ({run.champion.family}); only the data is newer.
      </p>
    </Panel>
  );
}

function Fact({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="num mt-0.5 text-[15px]">{value}</dd>
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Every run
// --------------------------------------------------------------------------------------

function CostByRun({ runs }: { runs: RetrainRun[] }) {
  const data = [...runs].reverse().map((r) => {
    const { before, after } = effectsOf(r);
    return { run: `Run ${r.id}${r.outcome === "promoted" ? " (switched)" : ""}`, change: Math.round(after.cost - before.cost) };
  });
  const signed = (v: number) => (v === 0 ? "R$0" : `${v > 0 ? "+" : "−"}${money(Math.abs(v))}`);
  return (
    <Panel className="p-5">
      <h2 className="font-medium">Did each new model cost more or less than the old one?</h2>
      <p className="mt-0.5 mb-3 text-xs text-muted">
        Change in total cost on the test returns. Below zero (teal) the new model was cheaper, above zero (red) it cost more.
      </p>
      <div className="h-[220px]">
        <ResponsiveContainer>
          <BarChart data={data} margin={{ top: 16, right: 8, bottom: 0, left: 8 }}>
            <CartesianGrid stroke={CHART.line} vertical={false} />
            <XAxis dataKey="run" tick={CHART.tick} tickLine={false} axisLine={false} />
            <YAxis tick={CHART.tick} tickLine={false} axisLine={false} tickFormatter={signed} width={70} />
            <ReferenceLine y={0} stroke={CHART.ink} />
            <Tooltip contentStyle={CHART.tooltip} cursor={{ fill: "#efefec" }} formatter={(v) => [signed(Number(v)), "Cost change"]} />
            <Bar dataKey="change" maxBarSize={56} isAnimationActive={false}>
              {data.map((d) => (
                <Cell key={d.run} fill={d.change > 0 ? CHART.high : CHART.accent} />
              ))}
              <LabelList dataKey="change" position="top" formatter={(v: unknown) => signed(Number(v))} style={{ fontSize: 11, fontFamily: "IBM Plex Mono, monospace", fill: CHART.ink }} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Panel>
  );
}

function History({ runs, selected, onSelect }: { runs: RetrainRun[]; selected: number; onSelect: (id: number) => void }) {
  return (
    <Panel className="overflow-x-auto">
      <h2 className="px-5 pt-5 pb-2 font-medium">All runs</h2>
      <table className="w-full text-[13px]">
        <thead>
          <tr className="border-b border-line">
            <th className={th}>Run</th>
            <th className={th}>Date</th>
            <th className={th}>Result</th>
            <th className={th}>What happened</th>
            <th className={thNum}>Frauds caught</th>
            <th className={thNum}>Cost change</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((r) => {
            const { before, after } = effectsOf(r);
            const fraud = after.caught - before.caught;
            const cost = after.cost - before.cost;
            const active = r.id === selected;
            return (
              <tr
                key={r.id}
                tabIndex={0}
                aria-selected={active}
                onClick={() => onSelect(r.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelect(r.id);
                  }
                }}
                className={cx(row, "cursor-pointer transition-colors duration-150 hover:bg-sunken focus-visible:outline-none focus-visible:bg-accent-soft", active && "bg-accent-soft/60")}
              >
                <td className={cx(td, "num")}>{r.id}</td>
                <td className={cx(td, "whitespace-nowrap")}>{formatDate(r.finished_at)}</td>
                <td className={td}>
                  <OutcomeBadge outcome={r.outcome} />
                </td>
                <td className={cx(td, "min-w-[320px] text-ink-2")}>{headline(r)}</td>
                <td className={cx(tdNum, fraud > 0 ? "text-accent" : fraud < 0 ? "text-high" : "text-muted")}>
                  {fraud === 0 ? "0" : `${fraud > 0 ? "+" : "−"}${count(Math.abs(fraud))}`}
                </td>
                <td className={cx(tdNum, Math.abs(cost) < 1 ? "text-muted" : cost < 0 ? "text-accent" : "text-high")}>
                  {Math.abs(cost) < 1 ? "0" : `${cost > 0 ? "+" : "−"}${money(Math.abs(cost))}`}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Panel>
  );
}

const TERMS: [string, string][] = [
  ["Old model", "The model that was scoring returns when the run started."],
  ["New model", "The same kind of model, trained again with the latest analyst reviews."],
  ["Test returns", "Recent returns kept aside. Neither model learns from them, so the comparison is fair."],
  ["Total cost", "Refunds lost to missed fraud, plus R$ of analyst time per held return, plus the cost of holding an honest customer."],
  ["Ranking score (PR-AUC)", "From 0 to 1. How well the model puts fraud at the top of its list. Higher is better."],
];

function Terms() {
  return (
    <details className="rounded-ui border border-line bg-surface shadow-lying px-5 py-3 text-[13px]">
      <summary className="cursor-pointer font-medium select-none">What the terms mean</summary>
      <dl className="mt-3 grid gap-x-8 gap-y-2 sm:grid-cols-[180px_1fr]">
        {TERMS.map(([term, text]) => (
          <div key={term} className="contents">
            <dt className="font-medium">{term}</dt>
            <dd className="text-ink-2">{text}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
