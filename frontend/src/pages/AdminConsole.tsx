import { Download } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { get } from "../api/client";
import { useActivity, useReadiness, useRules, useScoringStats, useSummary } from "../api/hooks";
import type { LabelRow } from "../api/types";
import { ErrorState } from "../components/states";
import { row, td, tdNum, th, thNum } from "../components/table";
import { Button, ButtonLink, PageHeader, Panel } from "../components/ui";
import { CHART } from "../lib/chart";
import { cx } from "../lib/cx";
import { formatCount, formatDate, formatDateTime, formatMoneyRound, formatPercent, parseUtc } from "../lib/format";

/**
 * The admin's home: is the system healthy, is the backlog under control, what is the
 * team deciding, and which rules and models are live. Analysts never see this page
 * (the API also answers 403 to them for /admin/*).
 */
export function AdminConsole() {
  return (
    <>
      <PageHeader title="Admin console" />
      <p className="-mt-3 mb-6 max-w-2xl text-[13px] text-muted">
        System health, the review backlog, what the team is deciding, and which rules and models are live.
      </p>
      <SystemStrip />
      <div className="mt-6 grid gap-6 lg:grid-cols-[360px_1fr]">
        <Backlog />
        <DecisionsChart />
      </div>
      <Team />
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <RulesSnapshot />
        <ModelsAndLabels />
      </div>
    </>
  );
}

function Check({ label, ok, detail }: { label: string; ok: boolean | undefined; detail?: string }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-1 flex items-center gap-1.5 text-[13px]">
        {ok === undefined ? (
          <span className="skeleton inline-block h-3 w-16" />
        ) : (
          <>
            <span className={cx("inline-block size-2 rounded-full", ok ? "bg-low" : "bg-high")} aria-hidden="true" />
            <span className={ok ? "text-ink" : "font-medium text-high"}>{ok ? "OK" : "Down"}</span>
            {detail && <span className="num truncate text-xs text-muted">{detail}</span>}
          </>
        )}
      </dd>
    </div>
  );
}

function SystemStrip() {
  const ready = useReadiness();
  const stats = useScoringStats();
  const r = ready.data;
  const s = stats.data;
  return (
    <Panel className="p-5">
      <h2 className="mb-4 font-medium">System</h2>
      {ready.isError && !r && (
        <p role="alert" className="mb-3 text-[13px] text-high">
          Health check failed: {ready.error.message}
        </p>
      )}
      <dl className="grid grid-cols-2 gap-x-8 gap-y-4 md:grid-cols-3 xl:grid-cols-6">
        <Check label="Database" ok={r ? r.database === "ok" : undefined} />
        <Check label="Redis cache" ok={r ? r.redis === "ok" : undefined} />
        <div className="col-span-2">
          <dt className="text-xs text-muted">Scoring with</dt>
          <dd className="mt-1 text-[13px]">
            {r ? (
              r.scorer === "model" ? (
                <>
                  Model <span className="num text-xs text-ink-2">{r.model_version}</span>
                </>
              ) : (
                <span className="font-medium text-medium">Rule fallback: the model is not loaded</span>
              )
            ) : (
              <span className="skeleton inline-block h-3 w-40" />
            )}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted" title="Time the API took to score live requests (median and 95th percentile)">
            Live scoring time
          </dt>
          <dd className="mt-1 text-[13px]">
            {s ? (
              s.latency_p50_ms === null ? (
                <span className="text-muted">No live scores yet</span>
              ) : (
                <span className="num">
                  p50 {s.latency_p50_ms} ms · p95 {s.latency_p95_ms} ms
                </span>
              )
            ) : (
              <span className="skeleton inline-block h-3 w-28" />
            )}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Scores made</dt>
          <dd className="mt-1 text-[13px]">
            {s ? (
              <>
                <span className="num">{formatCount(s.total_scores)}</span>
                <span className="ml-1.5 text-xs text-muted">
                  {formatCount(s.api_scores)} live · {formatCount(s.batch_scores)} batch
                  {s.rules_scores > 0 && ` · ${formatCount(s.rules_scores)} by rules`}
                </span>
              </>
            ) : (
              <span className="skeleton inline-block h-3 w-28" />
            )}
          </dd>
        </div>
      </dl>
    </Panel>
  );
}

function Backlog() {
  const summary = useSummary();
  const activity = useActivity();
  const [now] = useState(() => Date.now());
  const oldest = activity.data?.oldest_open_case_at;
  const days = oldest ? Math.floor((now - parseUtc(oldest).getTime()) / 86_400_000) : null;
  return (
    <Panel className="flex flex-col p-5">
      <h2 className="font-medium">Review backlog</h2>
      <p className="num mt-4 text-[40px] leading-none font-medium tracking-[-0.02em]">
        {summary.data ? formatCount(summary.data.open_review_cases) : "..."}
      </p>
      <p className="mt-1.5 text-[13px] text-muted">returns waiting for an analyst</p>
      <dl className="mt-5 grid grid-cols-2 gap-4 border-t border-line pt-4 text-[13px]">
        <div>
          <dt className="text-xs text-muted">Refunds on hold</dt>
          <dd className="num mt-0.5">{summary.data ? formatMoneyRound(summary.data.refund_at_risk) : "..."}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Oldest open case</dt>
          <dd className="mt-0.5">
            {oldest ? (
              <span className="num">{days === 0 ? "Today" : `${days} ${days === 1 ? "day" : "days"}`}</span>
            ) : (
              <span className="text-muted">None open</span>
            )}
          </dd>
        </div>
      </dl>
      <div className="mt-auto flex gap-2 pt-5">
        <ButtonLink to="/queue?score=90-100" variant="primary">
          Riskiest cases first
        </ButtonLink>
        <ButtonLink to="/queue">Whole queue</ButtonLink>
      </div>
    </Panel>
  );
}

function DecisionsChart() {
  const activity = useActivity();
  const data = (activity.data?.decisions_by_day ?? []).map((d) => ({
    day: d.day,
    Fraud: d.fraud,
    Legit: d.legit,
  }));
  return (
    <Panel className="p-5">
      <h2 className="font-medium">How many cases does the team decide each day?</h2>
      <p className="mt-0.5 text-xs text-muted">Last 30 days, split by verdict.</p>
      <div className="mt-4 h-[220px]">
        {activity.isError ? (
          <ErrorState error={activity.error} onRetry={() => void activity.refetch()} />
        ) : activity.isPending ? (
          <div className="skeleton h-full w-full" aria-hidden="true" />
        ) : data.length === 0 ? (
          <div className="flex h-full items-center justify-center rounded-ui border border-dashed border-line-strong text-[13px] text-muted">
            No decisions in the last 30 days. They appear here as analysts work the queue.
          </div>
        ) : (
          <ResponsiveContainer>
            <BarChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: -16 }}>
              <CartesianGrid vertical={false} stroke={CHART.line} />
              <XAxis dataKey="day" tickFormatter={(d: string) => formatDate(d).split(" ").slice(0, 2).join(" ")} tick={CHART.tick} tickLine={false} axisLine={{ stroke: CHART.line }} />
              <YAxis allowDecimals={false} tick={CHART.tick} tickLine={false} axisLine={false} />
              <Tooltip contentStyle={CHART.tooltip} labelFormatter={(d) => formatDate(String(d))} cursor={{ fill: "#efefec" }} />
              <Legend iconType="square" iconSize={10} wrapperStyle={{ fontSize: 12 }} formatter={(v: string) => <span style={{ color: "#45453f" }}>{v}</span>} />
              <Bar dataKey="Fraud" stackId="d" fill={CHART.high} maxBarSize={36} isAnimationActive={false} />
              <Bar dataKey="Legit" stackId="d" fill="#7a9a4a" maxBarSize={36} radius={[3, 3, 0, 0]} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
    </Panel>
  );
}

function Team() {
  const activity = useActivity();
  const people = activity.data?.analysts ?? [];
  return (
    <Panel className="mt-6">
      <h2 className="border-b border-line px-5 py-3 font-medium">Team</h2>
      {activity.isError && <ErrorState error={activity.error} onRetry={() => void activity.refetch()} />}
      <table className="w-full text-[13px]">
        <thead className="border-b border-line bg-page/60">
          <tr>
            <th className={th}>Person</th>
            <th className={th}>Role</th>
            <th className={thNum}>Decided</th>
            <th className={thNum}>Fraud</th>
            <th className={thNum}>Legit</th>
            <th className={thNum}>Fraud share</th>
            <th className={th}>Last decision</th>
          </tr>
        </thead>
        <tbody>
          {people.map((p) => (
            <tr key={p.user_id} className={row}>
              <td className={td}>
                <div className="font-medium">{p.full_name}</div>
                <div className="text-xs text-muted">{p.email}</div>
              </td>
              <td className={td}>
                {p.role === "admin" ? "Admin" : "Analyst"}
                {!p.is_active && <span className="ml-1.5 text-xs text-muted">(disabled)</span>}
              </td>
              <td className={tdNum}>{formatCount(p.decided)}</td>
              <td className={tdNum}>{formatCount(p.fraud)}</td>
              <td className={tdNum}>{formatCount(p.legit)}</td>
              <td className={tdNum}>{p.decided ? formatPercent(p.fraud / p.decided) : "n/a"}</td>
              <td className={`${td} text-ink-2`}>
                {p.last_decided_at ? formatDateTime(p.last_decided_at) : <span className="text-muted">Never</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

function RulesSnapshot() {
  const rules = useRules();
  const list = rules.data ?? [];
  const on = list.filter((r) => r.enabled);
  return (
    <Panel>
      <div className="flex items-center justify-between border-b border-line px-5 py-3">
        <h2 className="font-medium">Fallback rules</h2>
        <Link to="/rules" className="text-[13px] text-accent hover:underline">
          Edit rules
        </Link>
      </div>
      <p className="px-5 pt-3 text-xs text-muted">
        {list.length > 0 &&
          `${on.length} of ${list.length} rules on. They score returns only if the model cannot be loaded.`}
      </p>
      <ul className="px-5 py-3">
        {list.map((r) => (
          <li key={r.id} className="flex items-center gap-3 py-1 text-[13px]">
            <span className="h-1.5 w-24 shrink-0 rounded-r-[2px] bg-sunken" aria-hidden="true">
              <span
                className={cx("block h-1.5 rounded-r-[2px]", r.enabled ? "bg-accent" : "bg-line-strong")}
                style={{ width: `${r.weight}%` }}
              />
            </span>
            <span className="num w-6 text-right text-xs">{r.weight}</span>
            <span className={r.enabled ? "" : "text-muted line-through"}>{r.description}</span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function ModelsAndLabels() {
  const stats = useScoringStats();
  const [status, setStatus] = useState<string | null>(null);

  async function exportLabels() {
    setStatus("Preparing file...");
    try {
      const labels = await get<LabelRow[]>("/review-cases/labels");
      const lines = [
        "return_id,is_fraud,decided_at,model_version,score",
        ...labels.map((l) => [l.return_id, l.is_fraud, l.decided_at, l.model_version, l.score].join(",")),
      ];
      const url = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "returnguard-analyst-labels.csv";
      link.click();
      URL.revokeObjectURL(url);
      setStatus(`${labels.length} labels exported.`);
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "Export failed.");
    }
  }

  return (
    <Panel>
      <h2 className="border-b border-line px-5 py-3 font-medium">Models that scored returns</h2>
      <table className="w-full text-[13px]">
        <thead className="border-b border-line bg-page/60">
          <tr>
            <th className={th}>Version</th>
            <th className={thNum}>Scores</th>
            <th className={th}>Last used</th>
          </tr>
        </thead>
        <tbody>
          {stats.data?.versions.map((v) => (
            <tr key={`${v.model_version}-${v.scorer}`} className={row}>
              <td className={`${td} num text-xs`}>
                {v.model_version}
                {v.scorer === "rules" && <span className="ml-1.5 font-sans text-medium">rule fallback</span>}
              </td>
              <td className={tdNum}>{formatCount(v.scores)}</td>
              <td className={`${td} text-ink-2`}>{formatDateTime(v.last_scored_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="border-t border-line px-5 py-4">
        <h3 className="text-[13px] font-medium">Training labels</h3>
        <p className="mt-0.5 text-xs text-muted">
          Every analyst verdict as a labelled row, for retraining the model (Phase 6).
        </p>
        <div className="mt-3 flex items-center gap-3">
          <Button onClick={() => void exportLabels()}>
            <Download size={14} strokeWidth={1.75} aria-hidden="true" />
            Export labels (CSV)
          </Button>
          {status && <span className="text-xs text-muted">{status}</span>}
        </div>
      </div>
    </Panel>
  );
}
