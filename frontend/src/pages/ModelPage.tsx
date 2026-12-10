// Model performance: the production model's registry entry and the evaluation of
// its training run (models/evaluation_report.json, served by GET /model/report).
import type { ReactNode } from "react";
import { useSearchParams } from "react-router";
import { ApiError } from "../api/client";
import { useModelReport, useRetraining } from "../api/hooks";
import type { EvaluationReport, ExperimentRun, HoldoutMetrics, RetrainingOverview, RetrainRun } from "../api/types";
import {
  DivergingBars,
  DOWN,
  HBar,
  IntervalBar,
  PatternCard,
  PrCurves,
  PrecisionRecallByThreshold,
  ReliabilityChart,
  SeparationChart,
  ThresholdCostChart,
  TuningChart,
  UP,
} from "../components/ModelCharts";
import { EmptyState, ErrorState } from "../components/states";
import { row, td, tdNum, th, thNum } from "../components/table";
import { PageHeader, Panel } from "../components/ui";
import { cx } from "../lib/cx";
import { formatDate, formatDateTime, humanize } from "../lib/format";
import { bestTrial, candidatesOf, driftStatus, f3, money, overlapsProduction, pct, winnerOf } from "../lib/modelNotes";

const TABS = [
  ["overview", "Overview"],
  ["candidates", "Candidates"],
  ["threshold", "Threshold and cost"],
  ["calibration", "Calibration"],
  ["features", "Features"],
  ["data", "Data and drift"],
  ["training", "Training runs"],
  ["retraining", "Retraining"],
] as const;
type Tab = (typeof TABS)[number][0];

export function ModelPage() {
  const report = useModelReport();
  return (
    <>
      <PageHeader title="Model" />
      {report.isPending ? (
        <div className="space-y-4" aria-busy="true">
          <div className="skeleton h-16 w-full" />
          <div className="skeleton h-[320px] w-full" />
        </div>
      ) : report.isError ? (
        <Panel>
          {report.error instanceof ApiError && report.error.status === 404 ? (
            <EmptyState title="No evaluation report">
              Training writes <code className="font-mono">models/evaluation_report.json</code>. Run{" "}
              <code className="font-mono">docker compose --profile setup run --rm setup</code>, then reload.
            </EmptyState>
          ) : (
            <ErrorState error={report.error} onRetry={() => void report.refetch()} />
          )}
        </Panel>
      ) : (
        <Report r={report.data} />
      )}
    </>
  );
}

function Report({ r }: { r: EvaluationReport }) {
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find(([id]) => id === params.get("tab"))?.[0] ?? "overview") as Tab;
  const w = winnerOf(r);
  return (
    <>
      <RegistryStrip r={r} />
      <div role="tablist" aria-label="Model report" className="mt-6 mb-6 flex gap-1 overflow-x-auto border-b border-line">
        {TABS.map(([id, label]) => (
          <button
            key={id}
            role="tab"
            type="button"
            aria-selected={tab === id}
            onClick={() => setParams(id === "overview" ? {} : { tab: id }, { replace: true })}
            className={cx(
              "-mb-px border-b-2 px-3 py-2 text-[13px] whitespace-nowrap transition-colors duration-150",
              tab === id ? "border-accent font-medium text-ink" : "border-transparent text-muted hover:text-ink",
            )}
          >
            {label}
          </button>
        ))}
      </div>
      <div role="tabpanel">
        {tab === "overview" && <Overview r={r} />}
        {tab === "candidates" && <Candidates r={r} />}
        {tab === "threshold" && <Threshold r={r} />}
        {tab === "calibration" && <Calibration r={r} />}
        {tab === "features" && <Features r={r} />}
        {tab === "data" && <DataDrift r={r} />}
        {tab === "training" && <Training r={r} key={w.name} />}
        {tab === "retraining" && <Retraining />}
      </div>
    </>
  );
}

// --------------------------------------------------------------------------------------
// Building blocks
// --------------------------------------------------------------------------------------

function ChartPanel({ title, sub, children, className }: { title: string; sub?: string; children: ReactNode; className?: string }) {
  return (
    <Panel className={cx("p-5", className)}>
      <h2 className="font-medium">{title}</h2>
      {sub ? <p className="mt-0.5 mb-3 text-xs text-muted">{sub}</p> : <div className="mb-3" />}
      {children}
    </Panel>
  );
}

function Kv({ label, value, sub, mono = true, hint }: { label: string; value: ReactNode; sub?: string; mono?: boolean; hint?: string }) {
  return (
    <div title={hint}>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={cx("mt-1 text-[15px] leading-tight", mono ? "num" : "font-semibold")}>{value}</dd>
      {sub && <dd className="num mt-0.5 text-[11px] text-muted">{sub}</dd>}
    </div>
  );
}

function Tag({ tone, children }: { tone: "accent" | "muted" | "high"; children: ReactNode }) {
  const tones = {
    accent: "border-accent/30 bg-accent-soft text-accent",
    muted: "border-line bg-sunken text-ink-2",
    high: "border-high/30 bg-high-soft text-high",
  };
  return <span className={cx("ml-2 rounded-[3px] border px-1.5 py-px text-[11px] font-medium", tones[tone])}>{children}</span>;
}

function RegistryStrip({ r }: { r: EvaluationReport }) {
  const w = winnerOf(r);
  const test = r.split.sizes.find((s) => s.name === "Test");
  return (
    <Panel className="px-5 py-4">
      <dl className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-3 xl:grid-cols-6">
        <Kv label="Production model" value={w.name} mono={false} sub={`threshold ${r.threshold.chosen.toFixed(2)}`} />
        <Kv label="Trained" value={formatDate(r.generated_at)} sub={`${formatDateTime(r.generated_at).split(", ")[1] ?? ""} · seed ${r.seed} · ${r.n_trials} trials`} />
        <Kv label="Training window" value={`to ${r.split.valid_start}`} sub={`calibration to ${r.split.test_start}`} />
        <Kv label="Holdout" value={`from ${r.split.test_start}`} sub={`${test?.returns.toLocaleString("en-US") ?? "n/a"} returns, ${pct(test?.fraud_rate, 1)} fraud`} />
        <Kv label="Holdout PR-AUC" value={f3(w.test_pr_auc)} sub={`95% CI ${f3(w.test_pr_auc_low)} to ${f3(w.test_pr_auc_high)}`} />
        <Kv label="Selection metric" value="Tuning PR-AUC" mono={false} sub={`${f3(w.tuning_score)} · time-fold CV`} />
      </dl>
      <LiveModelNote />
    </Panel>
  );
}

/** Shown when retraining has replaced the model this report describes. */
function LiveModelNote() {
  const { data } = useRetraining();
  if (!data || data.live.source !== "retraining") return null;
  const run = data.runs.find((x) => x.outcome === "promoted" && x.challenger.version === data.live.version);
  return (
    <p className="mt-4 border-t border-line pt-3 text-xs text-ink-2">
      Live: <span className="font-mono">{data.live.version}</span>
      {run ? `, promoted by retraining run ${run.id} on ${formatDate(run.finished_at)}` : ", promoted by retraining"}
      {data.live.threshold != null && ` · threshold ${data.live.threshold.toFixed(2)}`}. Figures on this page are from
      the initial training run; see Retraining for the live model's holdout results.
    </p>
  );
}

// --------------------------------------------------------------------------------------
// Overview
// --------------------------------------------------------------------------------------

function Overview({ r }: { r: EvaluationReport }) {
  const w = winnerOf(r);
  const none = r.costs[0]?.total_cost ?? null;
  const rules = r.models.find((m) => m.name === "Rule baseline");
  const c = r.confusion;
  return (
    <div className="space-y-6">
      <Panel className="px-5 py-4">
        <dl className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-3 xl:grid-cols-6">
          <Kv label="PR-AUC" value={f3(w.test_pr_auc)} sub={rules ? `rules ${f3(rules.test_pr_auc)}` : undefined} />
          <Kv label="ROC-AUC" value={f3(w.test_roc_auc)} />
          <Kv label="Recall at threshold" value={pct(w.test_recall, 1)} sub={`${c.tp} of ${c.tp + c.fn} fraud`} />
          <Kv label="Precision at threshold" value={pct(w.test_precision, 1)} sub={`${c.tp} of ${c.tp + c.fp} holds`} />
          <Kv label="Hold rate" value={pct(w.test_flag_rate, 1)} />
          <Kv label="Cost vs no screening" value={money(w.test_total_cost)} sub={none != null ? `saves ${money(none - w.test_total_cost)}` : undefined} />
        </dl>
      </Panel>
      <div className="grid gap-6 xl:grid-cols-[3fr_2fr]">
        <ChartPanel title="Precision-recall, holdout" sub="Select a model to highlight it. Dashed: rule baseline.">
          <PrCurves models={r.models} initial={w.name} />
        </ChartPanel>
        <ConfusionPanel r={r} />
      </div>
    </div>
  );
}

function ConfusionPanel({ r }: { r: EvaluationReport }) {
  const c = r.confusion;
  const cell = (n: number, label: string, tone?: string) => (
    <td className={cx("num px-3 py-4 text-right text-lg", tone)}>
      {n.toLocaleString("en-US")}
      <div className="text-[11px] font-normal text-muted">{label}</div>
    </td>
  );
  return (
    <ChartPanel title={`Confusion matrix at ${r.threshold.chosen.toFixed(2)}`} sub="Holdout returns.">
      <table className="w-full text-[13px]">
        <thead>
          <tr>
            <th className="w-1/3" />
            <th className={thNum}>Fraud</th>
            <th className={thNum}>Legit</th>
          </tr>
        </thead>
        <tbody>
          <tr className="border-t border-line">
            <th className={th}>Held</th>
            {cell(c.tp, "true positive", "font-medium text-accent")}
            {cell(c.fp, "false positive")}
          </tr>
          <tr className="border-t border-line">
            <th className={th}>Approved</th>
            {cell(c.fn, "false negative", "text-high")}
            {cell(c.tn, "true negative")}
          </tr>
        </tbody>
      </table>
    </ChartPanel>
  );
}

// --------------------------------------------------------------------------------------
// Candidates
// --------------------------------------------------------------------------------------

function Candidates({ r }: { r: EvaluationReport }) {
  return (
    <div className="space-y-6">
      <Panel className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line">
              <th className={th}>Model</th>
              <th className={thNum} title="Mean PR-AUC over the time folds used for selection">
                Tuning PR-AUC
              </th>
              <th className={thNum}>Valid PR-AUC</th>
              <th className={thNum}>Holdout PR-AUC</th>
              <th className={th}>95% CI (0.2 to 0.9)</th>
              <th className={thNum}>ROC-AUC</th>
              <th className={thNum}>Recall @ 80% precision</th>
              <th className={thNum}>Precision top 5%</th>
              <th className={thNum}>Threshold</th>
              <th className={thNum}>Holdout cost</th>
            </tr>
          </thead>
          <tbody>
            {r.models.map((m) => (
              <tr key={m.name} className={cx(row, m.role === "winner" && "bg-accent-soft/60")}>
                <td className={cx(td, "whitespace-nowrap")}>
                  <span className={cx(m.role === "winner" && "font-semibold")}>{m.name}</span>
                  {m.role === "winner" && <Tag tone="accent">production</Tag>}
                  {m.role === "reference" && <Tag tone="muted">baseline</Tag>}
                  {overlapsProduction(r, m) && m.role === "candidate" && (
                    <span title="95% intervals overlap the production model">
                      <Tag tone="muted">within CI</Tag>
                    </span>
                  )}
                </td>
                <td className={tdNum}>{f3(m.tuning_score)}</td>
                <td className={tdNum}>{f3(m.valid_pr_auc)}</td>
                <td className={cx(tdNum, m.role === "winner" && "font-semibold")}>{f3(m.test_pr_auc)}</td>
                <td className={cx(td, "w-[18%]")}>
                  <IntervalBar m={m} />
                </td>
                <td className={tdNum}>{f3(m.test_roc_auc)}</td>
                <td className={tdNum}>{pct(m.test_recall_at_80_precision)}</td>
                <td className={tdNum}>{pct(m.test_precision_top_5pct)}</td>
                <td className={tdNum}>{m.threshold == null ? "n/a" : m.threshold.toFixed(2)}</td>
                <td className={tdNum}>{money(m.test_total_cost)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
      <p className="-mt-3 text-xs text-muted">
        Selection by tuning PR-AUC on time folds; holdout scored once after selection. CI: 300 bootstrap resamples of the
        holdout.
      </p>
      <ChartPanel title="Precision-recall, holdout" sub="Select a model to highlight it. Dashed: rule baseline.">
        <PrCurves models={r.models} initial={winnerOf(r).name} />
      </ChartPanel>
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Threshold and cost
// --------------------------------------------------------------------------------------

function Threshold({ r }: { r: EvaluationReport }) {
  const maxCost = Math.max(...r.costs.map((x) => x.total_cost ?? 0), 1);
  return (
    <div className="space-y-6">
      <Panel className="px-5 py-4">
        <dl className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-4">
          <Kv label="Hold threshold" value={r.threshold.chosen.toFixed(2)} sub="min. cost on validation" />
          <Kv label="Missed fraud" value="refund amount" mono={false} sub="lost per false negative" />
          <Kv label="Review cost" value={money(r.cost_model.review_cost)} sub="per hold" />
          <Kv label="Customer friction" value={money(r.cost_model.honest_friction_cost)} sub="per false positive" />
        </dl>
      </Panel>
      <div className="grid gap-6 xl:grid-cols-2">
        <ChartPanel title="Total cost by threshold" sub={`${r.winner}, validation and holdout.`}>
          <ThresholdCostChart report={r} />
        </ChartPanel>
        <ChartPanel title="Precision, recall and hold rate by threshold" sub="Holdout.">
          <PrecisionRecallByThreshold report={r} />
        </ChartPanel>
      </div>
      <Panel className="overflow-x-auto">
        <h2 className="px-5 pt-5 pb-2 font-medium">Decision policies, holdout</h2>
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line">
              <th className={th}>Policy</th>
              <th className={thNum}>Held</th>
              <th className={thNum}>Precision</th>
              <th className={thNum}>Recall</th>
              <th className={thNum}>Fraud lost</th>
              <th className={thNum}>Review + friction</th>
              <th className={th}>Total cost</th>
              <th className={thNum}>Saving</th>
            </tr>
          </thead>
          <tbody>
            {r.costs.map((x) => {
              const ours = x.policy.startsWith(r.winner);
              return (
                <tr key={x.policy} className={cx(row, ours && "bg-accent-soft/60")}>
                  <td className={td}>{x.policy}</td>
                  <td className={tdNum}>{pct(x.flag_rate, 1)}</td>
                  <td className={tdNum}>{pct(x.precision, 1)}</td>
                  <td className={tdNum}>{pct(x.recall, 1)}</td>
                  <td className={tdNum}>{money(x.fraud_refunds_lost)}</td>
                  <td className={tdNum}>{money((x.review_cost ?? 0) + (x.friction_cost ?? 0))}</td>
                  <td className={cx(td, "w-[22%]")}>
                    <HBar label="" value={x.total_cost ?? 0} max={maxCost} labelWidth="0" colour={ours ? "bg-accent" : "bg-line-strong"} text={money(x.total_cost)} />
                  </td>
                  <td className={tdNum}>{money(x.saving_vs_no_screening)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Calibration
// --------------------------------------------------------------------------------------

function Calibration({ r }: { r: EvaluationReport }) {
  return (
    <div className="space-y-6">
      <Panel className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line">
              <th className={th}>{r.winner}, holdout</th>
              <th className={thNum}>Brier score</th>
              <th className={thNum} title="Expected calibration error, 10 bins">
                ECE
              </th>
              <th className={thNum}>Mean predicted</th>
              <th className={thNum}>Observed fraud rate</th>
            </tr>
          </thead>
          <tbody>
            {r.calibration.summary.map((s) => (
              <tr key={s.name} className={row}>
                <td className={td}>{s.name === "After calibration" ? "Platt-scaled (in production)" : "Raw model output"}</td>
                <td className={tdNum}>{f3(s.brier)}</td>
                <td className={tdNum}>{f3(s.ece)}</td>
                <td className={tdNum}>{pct(s.mean_predicted, 1)}</td>
                <td className={tdNum}>{pct(s.actual_rate, 1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
      <div className="grid gap-6 xl:grid-cols-2">
        <ChartPanel title="Reliability" sub="Predicted vs observed fraud rate, 10 bins (bins under 15 returns hidden).">
          <ReliabilityChart before={r.calibration.before} after={r.calibration.after} />
        </ChartPanel>
        <ChartPanel title="Score distribution by label" sub="Share of each class per probability bin, holdout.">
          <SeparationChart report={r} />
        </ChartPanel>
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Features
// --------------------------------------------------------------------------------------

function Features({ r }: { r: EvaluationReport }) {
  const maxImp = r.importance[0]?.mean_abs_shap ?? 1;
  const maxW = Math.max(...r.logistic_weights.map((x) => Math.abs(x.weight)), 0.01);
  return (
    <div className="space-y-6">
      <div className="grid gap-6 xl:grid-cols-2">
        <ChartPanel title="Feature importance" sub={`${r.winner}, mean |SHAP| (log-odds), 1,000 holdout returns.`}>
          {r.importance.slice(0, 15).map((x) => (
            <HBar key={x.feature} label={x.feature} value={x.mean_abs_shap} max={maxImp} text={x.mean_abs_shap.toFixed(3)} />
          ))}
        </ChartPanel>
        <ChartPanel title="Baseline coefficients" sub="Logistic regression, standardised inputs. Odds ratio per standard deviation = e^weight.">
          <DivergingBars
            rows={r.logistic_weights.map((x) => ({ label: x.feature, value: x.weight, hint: `odds ratio ${x.odds_ratio.toFixed(2)}` }))}
            max={maxW}
            labelWidth="minmax(0,14rem)"
            format={(v) => `${v >= 0 ? "+" : ""}${v.toFixed(2)}`}
          />
          <PushLegend />
        </ChartPanel>
      </div>
      <div>
        <h2 className="mb-3 font-medium">Feature effects</h2>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {r.patterns.map((p) => (
            <PatternCard key={p.feature} pattern={p} />
          ))}
        </div>
        <PushLegend />
      </div>
      <div className="grid gap-6 xl:grid-cols-2">
        <Panel className="overflow-x-auto">
          <h2 className="px-5 pt-5 pb-2 font-medium">Recall by fraud pattern, holdout</h2>
          <table className="w-full text-[13px]">
            <thead>
              <tr className="border-b border-line">
                <th className={th}>Pattern</th>
                <th className={thNum}>Fraud returns</th>
                <th className={thNum}>Rules (High band)</th>
                <th className={thNum}>{r.winner}</th>
              </tr>
            </thead>
            <tbody>
              {r.pattern_recall.map((p) => (
                <tr key={p.pattern} className={row}>
                  <td className={td}>{humanize(p.pattern)}</td>
                  <td className={tdNum}>{p.fraud_returns}</td>
                  <td className={tdNum}>{pct(p.rules_high_band)}</td>
                  <td className={cx(tdNum, "font-medium")}>{pct(p.model)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
        <Panel className="overflow-x-auto">
          <h2 className="px-5 pt-5 pb-2 font-medium">Highest-scored holdout returns</h2>
          <table className="w-full text-[13px]">
            <thead>
              <tr className="border-b border-line">
                <th className={th}>Return</th>
                <th className={thNum}>p(fraud)</th>
                <th className={th}>Label</th>
                <th className={th}>Top reasons</th>
              </tr>
            </thead>
            <tbody>
              {r.examples.map((e) => (
                <tr key={e.return_id} className={row}>
                  <td className={cx(td, "font-mono text-xs")}>{e.return_id}</td>
                  <td className={tdNum}>{e.fraud_probability.toFixed(2)}</td>
                  <td className={cx(td, "whitespace-nowrap")}>{e.is_fraud ? humanize(e.fraud_pattern) : "Legit"}</td>
                  <td className={cx(td, "text-xs text-ink-2")}>{e.reasons.join("; ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>
    </div>
  );
}

function PushLegend() {
  return (
    <div className="mt-3 flex gap-4 text-xs text-ink-2">
      <span className="flex items-center gap-1.5">
        <span className="size-2.5 rounded-[2px]" style={{ background: UP }} /> raises fraud score
      </span>
      <span className="flex items-center gap-1.5">
        <span className="size-2.5 rounded-[2px]" style={{ background: DOWN }} /> lowers fraud score
      </span>
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Data and drift
// --------------------------------------------------------------------------------------

function ExperimentTable({ title, runs, cols, sub }: { title: string; sub: string; runs: ExperimentRun[]; cols: [string, keyof ExperimentRun, "num" | "pct"][] }) {
  return (
    <Panel className="overflow-x-auto">
      <h2 className="px-5 pt-5 font-medium">{title}</h2>
      <p className="px-5 pb-2 text-xs text-muted">{sub}</p>
      <table className="w-full text-[13px]">
        <thead>
          <tr className="border-b border-line">
            <th className={th}>Variant</th>
            {cols.map(([label]) => (
              <th key={label} className={thNum}>
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {runs.map((run, i) => (
            <tr key={run.label} className={cx(row, i === 0 && "bg-accent-soft/60")}>
              <td className={td}>
                {run.label.replace(" (what the models use)", "")}
                {i === 0 && <Tag tone="accent">in production</Tag>}
              </td>
              {cols.map(([label, key, kind]) => {
                const v = run[key] as number | null | undefined;
                return (
                  <td key={label} className={tdNum}>
                    {kind === "pct" ? pct(v, 1) : f3(v)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

function DataDrift({ r }: { r: EvaluationReport }) {
  const total = r.split.sizes.reduce((a, s) => a + s.returns, 0) || 1;
  const window = {
    Train: `before ${r.split.valid_start}`,
    Valid: `${r.split.valid_start} to ${r.split.test_start}`,
    Test: `from ${r.split.test_start}`,
  } as Record<string, string>;
  const use = { Train: "fit", Valid: "calibration, threshold", Test: "holdout evaluation" } as Record<string, string>;
  const p = r.experiments.params;
  const ablationNote = `Fixed LightGBM (${Object.entries(p)
    .filter(([k]) => k !== "objective")
    .map(([k, v]) => `${k}=${String(v)}`)
    .join(", ")}), one change per variant.`;
  return (
    <div className="space-y-6">
      <Panel className="p-5">
        <h2 className="mb-3 font-medium">Time-based split</h2>
        <div className="flex h-8 overflow-hidden rounded-ui" role="img" aria-label="Train, validation and holdout shares">
          {r.split.sizes.map((s) => (
            <div
              key={s.name}
              className={cx("flex items-center px-3 text-xs font-medium", s.name === "Train" ? "bg-line-strong text-ink" : s.name === "Valid" ? "bg-accent/60 text-white" : "bg-accent text-white")}
              style={{ width: `${(s.returns / total) * 100}%` }}
            >
              {s.name === "Test" ? "Holdout" : s.name}
            </div>
          ))}
        </div>
        <table className="mt-4 w-full text-[13px]">
          <thead>
            <tr className="border-b border-line">
              <th className={th}>Set</th>
              <th className={th}>Window</th>
              <th className={th}>Used for</th>
              <th className={thNum}>Returns</th>
              <th className={thNum}>Fraud rate</th>
            </tr>
          </thead>
          <tbody>
            {r.split.sizes.map((s) => (
              <tr key={s.name} className={row}>
                <td className={cx(td, "font-medium")}>{s.name === "Test" ? "Holdout" : s.name}</td>
                <td className={cx(td, "num")}>{window[s.name]}</td>
                <td className={cx(td, "text-ink-2")}>{use[s.name]}</td>
                <td className={tdNum}>{s.returns.toLocaleString("en-US")}</td>
                <td className={tdNum}>{pct(s.fraud_rate, 1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-3 text-xs text-muted">
          {r.split.dropped_unlabelled.toLocaleString("en-US")} returns excluded from train/valid: label available only
          after the cut-off. Tuning folds start {r.split.tuning_fold_start}.
        </p>
      </Panel>

      <Panel className="overflow-x-auto">
        <h2 className="px-5 pt-5 pb-2 font-medium">Feature stability (median)</h2>
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line">
              <th className={th}>Feature</th>
              <th className={thNum}>Train</th>
              <th className={thNum}>Valid</th>
              <th className={thNum}>Holdout</th>
              <th className={th}>Status</th>
            </tr>
          </thead>
          <tbody>
            {r.experiments.drift.medians.map((m) => {
              const status = driftStatus(m.train_median, m.test_median);
              return (
                <tr key={m.feature} className={row}>
                  <td className={cx(td, "font-mono text-xs")}>{m.feature}</td>
                  <td className={tdNum}>{m.train_median?.toFixed(1) ?? "n/a"}</td>
                  <td className={tdNum}>{m.valid_median?.toFixed(1) ?? "n/a"}</td>
                  <td className={tdNum}>{m.test_median?.toFixed(1) ?? "n/a"}</td>
                  <td className={td}>
                    {status === "drift" ? <Tag tone="high">drifting</Tag> : <Tag tone="muted">stable</Tag>}
                    <span className="ml-2 text-xs text-muted">{m.drifting ? "excluded" : "in model"}</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Panel>

      <div className="grid gap-6 xl:grid-cols-2">
        <ExperimentTable
          title="Ablation: time-drifting features"
          sub={ablationNote}
          runs={r.experiments.drift.runs}
          cols={[
            ["Valid PR-AUC", "valid_pr_auc", "num"],
            ["Holdout PR-AUC", "test_pr_auc", "num"],
            ["Holdout ECE", "test_ece", "num"],
          ]}
        />
        <ExperimentTable
          title="Ablation: class weighting"
          sub={`Fraud share in train ${pct(r.experiments.class_weight.fraud_share_train, 1)}. ${ablationNote}`}
          runs={r.experiments.class_weight.runs}
          cols={[
            ["Valid PR-AUC", "valid_pr_auc", "num"],
            ["ECE (raw)", "valid_ece", "num"],
            ["Mean predicted", "valid_mean_predicted", "pct"],
            ["Observed", "valid_actual_rate", "pct"],
          ]}
        />
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Training runs
// --------------------------------------------------------------------------------------

function Training({ r }: { r: EvaluationReport }) {
  const [params, setParams] = useSearchParams();
  const cands = candidatesOf(r).filter((m) => m.tuning);
  const m = cands.find((c) => c.name === params.get("candidate")) ?? cands.find((c) => c.role === "winner") ?? cands[0];
  if (!m?.tuning) return null;
  const t = m.tuning;
  const imp = Object.entries(t.param_importance).sort((a, b) => b[1] - a[1]);
  return (
    <div className="space-y-6">
      <div role="group" aria-label="Candidate" className="flex flex-wrap gap-1.5">
        {cands.map((c) => (
          <button
            key={c.name}
            type="button"
            aria-pressed={c.name === m.name}
            onClick={() => setParams({ tab: "training", candidate: c.name }, { replace: true })}
            className={cx(
              "h-7 rounded-ui border px-2.5 text-xs transition-colors duration-150",
              c.name === m.name ? "border-accent bg-accent-soft font-medium text-accent" : "border-line bg-surface text-ink-2 hover:bg-sunken",
            )}
          >
            {c.name}
          </button>
        ))}
      </div>
      <Panel className="px-5 py-4">
        <dl className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-5">
          <Kv label="Sampler" value="Optuna TPE" mono={false} sub={`seed ${r.seed}`} />
          <Kv label="Trials" value={t.history.length} />
          <Kv label="Best trial" value={`#${bestTrial(t.history) ?? "n/a"}`} sub={`score ${f3(m.tuning_score)}`} />
          <Kv label="Fold scores" value={t.fold_scores.map((v) => v.toFixed(3)).join(" / ")} sub="PR-AUC per time fold" />
          <Kv label="Trees (early stopping)" value={t.n_trees ?? "n/a"} />
        </dl>
      </Panel>
      <div className="grid gap-6 xl:grid-cols-[3fr_2fr]">
        <ChartPanel title="Search history" sub="Mean PR-AUC per trial; line = best so far.">
          <TuningChart model={m} />
        </ChartPanel>
        <ChartPanel title="Hyperparameter importance" sub="fANOVA, share of score variance.">
          {imp.length ? (
            imp.map(([k, v]) => <HBar key={k} label={k} value={v} max={imp[0]?.[1] ?? 1} text={pct(v)} />)
          ) : (
            <p className="text-[13px] text-muted">Not enough trials.</p>
          )}
        </ChartPanel>
      </div>
      <Panel className="p-5">
        <h2 className="mb-3 font-medium">Selected hyperparameters</h2>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-3 xl:grid-cols-5">
          {Object.entries(m.params)
            .sort(([a], [b]) => a.localeCompare(b))
            .map(([k, v]) => (
              <div key={k}>
                <dt className="font-mono text-[11px] text-muted">{k}</dt>
                <dd className="num text-[13px]">{typeof v === "number" ? (Number.isInteger(v) ? v : v.toPrecision(3)) : String(v)}</dd>
              </div>
            ))}
        </dl>
      </Panel>
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Retraining: analyst verdicts as labels, champion vs challenger
// --------------------------------------------------------------------------------------

function Retraining() {
  const q = useRetraining();
  if (q.isPending) return <div className="skeleton h-[320px] w-full" aria-busy="true" />;
  if (q.isError)
    return (
      <Panel>
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      </Panel>
    );
  const d = q.data;
  const latest = d.runs[0];
  return (
    <div className="space-y-6">
      <LabelStrip d={d} />
      {latest ? (
        <>
          <div className="grid gap-6 xl:grid-cols-[3fr_2fr]">
            <HeadToHead run={latest} />
            <RunData run={latest} d={d} />
          </div>
          <RunHistory runs={d.runs} />
        </>
      ) : (
        <Panel>
          <EmptyState title="No retraining runs yet">
            Runs appear here after <code className="font-mono">docker compose run --rm retrain</code>. A run needs{" "}
            {d.policy.min_new_labels} new analyst verdicts.
          </EmptyState>
        </Panel>
      )}
    </div>
  );
}

function LabelStrip({ d }: { d: RetrainingOverview }) {
  const l = d.labels;
  const last = d.runs[0];
  const ready = l.since_last_run >= d.policy.min_new_labels;
  return (
    <Panel className="px-5 py-4">
      <dl className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-3 xl:grid-cols-6">
        <Kv label="Analyst verdicts" value={l.total.toLocaleString("en-US")} sub={`${l.fraud.toLocaleString("en-US")} fraud · ${l.legit.toLocaleString("en-US")} legit`} />
        <Kv
          label="Not yet trained on"
          value={l.since_last_run.toLocaleString("en-US")}
          sub={ready ? "ready for the next run" : `${d.policy.min_new_labels} needed for a run`}
        />
        <Kv label="Confirmed fraud" value={pct(l.total ? l.fraud / l.total : null, 1)} sub="share of reviewed holds" hint="Precision of the live hold rule, as judged by analysts" />
        <Kv
          label="Disagree with inspection"
          value={l.disagree_with_inspection.toLocaleString("en-US")}
          sub={l.total ? `${pct(l.disagree_with_inspection / l.total, 1)} of verdicts` : undefined}
          hint="Analyst verdict and inspection outcome differ. The analyst verdict is used for training."
        />
        <Kv
          label="Live model"
          value={<span className="font-mono text-[13px] break-all">{d.live.version}</span>}
          sub={d.live.source === "retraining" ? "promoted by retraining" : d.live.source === "rules" ? "rule fallback" : "initial training"}
        />
        <Kv label="Last run" value={last ? formatDate(last.finished_at) : "none"} sub={last ? `run ${last.id} · ${outcomeLabel(last.outcome).toLowerCase()}` : undefined} />
      </dl>
    </Panel>
  );
}

function outcomeLabel(o: RetrainRun["outcome"]) {
  return o === "promoted" ? "Promoted" : o === "kept" ? "Champion kept" : "Dry run";
}

function OutcomeTag({ outcome }: { outcome: RetrainRun["outcome"] }) {
  return <Tag tone={outcome === "promoted" ? "accent" : "muted"}>{outcomeLabel(outcome)}</Tag>;
}

const METRIC_ROWS: [string, keyof HoldoutMetrics, "num" | "pct" | "money" | "thr", boolean][] = [
  ["PR-AUC", "pr_auc", "num", true],
  ["ROC-AUC", "roc_auc", "num", true],
  ["Recall @ 80% precision", "recall_at_80_precision", "pct", true],
  ["Hold threshold", "threshold", "thr", true],
  ["Precision at threshold", "precision", "pct", true],
  ["Recall at threshold", "recall", "pct", true],
  ["Hold rate", "hold_rate", "pct", false],
  ["Fraud refunds lost", "fraud_refunds_lost", "money", false],
  ["Total cost", "total_cost", "money", false],
];

function fmtMetric(v: number | null, kind: "num" | "pct" | "money" | "thr") {
  if (v == null) return "n/a";
  if (kind === "pct") return pct(v, 1);
  if (kind === "money") return money(v);
  if (kind === "thr") return v.toFixed(2);
  return f3(v);
}

function Delta({ a, b, kind, higherIsBetter }: { a: number | null; b: number | null; kind: "num" | "pct" | "money" | "thr"; higherIsBetter: boolean | null }) {
  if (a == null || b == null || kind === "thr") return <span className="text-muted">·</span>;
  const diff = b - a;
  const text =
    kind === "money" ? `${diff >= 0 ? "+" : "−"}${money(Math.abs(diff))}` : kind === "pct" ? `${diff >= 0 ? "+" : "−"}${Math.abs(diff * 100).toFixed(1)} pt` : `${diff >= 0 ? "+" : "−"}${Math.abs(diff).toFixed(3)}`;
  const tiny = Math.abs(diff) < (kind === "money" ? 1 : 0.0005);
  const good = higherIsBetter ? diff > 0 : diff < 0;
  const tone = tiny || higherIsBetter === null ? "text-muted" : good ? "text-accent" : "text-high";
  return <span className={tone}>{tiny ? "0" : text}</span>;
}

function HeadToHead({ run }: { run: RetrainRun }) {
  const lowerIsBetter = new Set<keyof HoldoutMetrics>(["fraud_refunds_lost", "total_cost"]);
  return (
    <Panel className="overflow-x-auto">
      <div className="flex flex-wrap items-baseline gap-x-2 px-5 pt-5">
        <h2 className="font-medium">Run {run.id}: champion vs challenger</h2>
        <OutcomeTag outcome={run.outcome} />
      </div>
      <p className="px-5 pb-3 text-xs text-muted">
        Holdout: {run.rows.holdout.rows.toLocaleString("en-US")} returns from {formatDate(run.holdout_from)} to {formatDate(run.data_end)},{" "}
        {run.rows.holdout.fraud.toLocaleString("en-US")} fraud. Each model at its own threshold.
      </p>
      <table className="w-full text-[13px]">
        <thead>
          <tr className="border-b border-line">
            <th className={th}>Holdout metric</th>
            <th className={thNum}>
              Champion
              <div className="font-mono text-[10px] font-normal">{run.champion.version}</div>
            </th>
            <th className={thNum}>
              Challenger
              <div className="font-mono text-[10px] font-normal">{run.challenger.version}</div>
            </th>
            <th className={thNum}>Change</th>
          </tr>
        </thead>
        <tbody>
          {METRIC_ROWS.map(([label, key, kind]) => {
            const a = run.champion.metrics[key] ?? null;
            const b = run.challenger.metrics[key] ?? null;
            return (
              <tr key={key} className={cx(row, key === "pr_auc" || key === "total_cost" ? "font-medium" : undefined)}>
                <td className={td}>{label}</td>
                <td className={tdNum}>{fmtMetric(a, kind)}</td>
                <td className={tdNum}>{fmtMetric(b, kind)}</td>
                <td className={tdNum}>
                  <Delta a={a} b={b} kind={kind} higherIsBetter={key === "hold_rate" ? null : !lowerIsBetter.has(key)} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Panel>
  );
}

function RunData({ run, d }: { run: RetrainRun; d: RetrainingOverview }) {
  const splits: [string, keyof RetrainRun["rows"]][] = [
    ["Training", "train"],
    ["Calibration", "calibration"],
    ["Holdout", "holdout"],
  ];
  return (
    <div className="space-y-6">
      <ChartPanel title="Promotion gate" sub="The challenger replaces the champion only if every check passes.">
        <ul className="space-y-2 text-[13px]">
          {run.checks.map((c) => (
            <li key={c.name} className="flex items-start gap-2">
              <span className={cx("mt-px w-9 shrink-0 text-[11px] font-medium", c.passed ? "text-accent" : "text-high")}>{c.passed ? "PASS" : "FAIL"}</span>
              <span>{c.detail}</span>
            </li>
          ))}
        </ul>
        <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 border-t border-line pt-4">
          <Kv label="PR-AUC tolerance" value={d.policy.max_pr_auc_drop.toFixed(3)} sub="max. drop vs champion" />
          <Kv label="Cost" value="not higher" mono={false} sub="holdout R$, own thresholds" />
          <Kv label="Holdout" value={pct(d.policy.holdout_share)} sub={`of customers from ${run.holdout_from}`} />
          <Kv label="Trigger" value={`${d.policy.min_new_labels} verdicts`} mono={false} sub="new since the last run" />
        </dl>
      </ChartPanel>
      <Panel className="overflow-x-auto">
        <h2 className="px-5 pt-5 pb-2 font-medium">Labelled returns in this run</h2>
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line">
              <th className={th}>Split</th>
              <th className={thNum}>Returns</th>
              <th className={thNum}>Fraud</th>
              <th className={thNum} title="Rows labelled by an analyst verdict instead of the inspection outcome">
                Analyst labels
              </th>
            </tr>
          </thead>
          <tbody>
            {splits.map(([label, key]) => (
              <tr key={key} className={row}>
                <td className={td}>{label}</td>
                <td className={tdNum}>{run.rows[key].rows.toLocaleString("en-US")}</td>
                <td className={tdNum}>{pct(run.rows[key].rows ? run.rows[key].fraud / run.rows[key].rows : null, 1)}</td>
                <td className={tdNum}>{run.rows[key].analyst.toLocaleString("en-US")}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="px-5 py-3 text-xs text-muted">
          {run.label_conflicts.toLocaleString("en-US")} verdicts overrode a different inspection outcome. Same model family and
          settings as the champion ({run.champion.family}); no hyperparameter search.
        </p>
      </Panel>
    </div>
  );
}

function RunHistory({ runs }: { runs: RetrainRun[] }) {
  return (
    <Panel className="overflow-x-auto">
      <h2 className="px-5 pt-5 pb-2 font-medium">Run history</h2>
      <table className="w-full text-[13px]">
        <thead>
          <tr className="border-b border-line">
            <th className={th}>Run</th>
            <th className={th}>Finished</th>
            <th className={th}>Outcome</th>
            <th className={thNum}>New verdicts</th>
            <th className={thNum}>Analyst labels in training</th>
            <th className={thNum}>PR-AUC champion</th>
            <th className={thNum}>PR-AUC challenger</th>
            <th className={thNum}>Cost change</th>
            <th className={th}>Live after run</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((r) => (
            <tr key={r.id} className={cx(row, r.outcome === "promoted" && "bg-accent-soft/60")}>
              <td className={cx(tdNum, "text-left")}>{r.id}</td>
              <td className={cx(td, "whitespace-nowrap")}>{formatDateTime(r.finished_at)}</td>
              <td className={cx(td, "whitespace-nowrap")}>
                <OutcomeTag outcome={r.outcome} />
              </td>
              <td className={tdNum}>{r.new_analyst_labels.toLocaleString("en-US")}</td>
              <td className={tdNum}>{r.rows.train.analyst.toLocaleString("en-US")}</td>
              <td className={tdNum}>{f3(r.champion.metrics.pr_auc)}</td>
              <td className={tdNum}>{f3(r.challenger.metrics.pr_auc)}</td>
              <td className={tdNum}>
                <Delta a={r.champion.metrics.total_cost} b={r.challenger.metrics.total_cost} kind="money" higherIsBetter={false} />
              </td>
              <td className={cx(td, "font-mono text-xs")}>{r.outcome === "promoted" ? r.challenger.version : r.champion.version}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}
