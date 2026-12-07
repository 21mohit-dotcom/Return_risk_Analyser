// Charts for the model selection page. Colour rules for this page:
// the model in focus is the teal accent, every other model is grey, the rule
// baseline is a dashed grey line. Pushes toward fraud are orange, toward honest
// are teal. Each chart's title is the question it answers.
import { useState } from "react";
import {
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { CalibrationBin, EvaluationReport, FeaturePattern, ModelResult } from "../api/types";
import { CHART } from "../lib/chart";
import { cx } from "../lib/cx";
import { f3, pct } from "../lib/modelNotes";

const GREY = "#b4b4ac";
const DARK_GREY = "#6a6a63";
export const UP = "#c2410c"; // pushes toward fraud
export const DOWN = "#0f766e"; // pushes toward honest

const axis = { tick: CHART.tick, tickLine: false, axisLine: { stroke: CHART.line } } as const;

// --------------------------------------------------------------------------------------
// Ranking
// --------------------------------------------------------------------------------------

/** PR curves with one model in focus; the chips pick which one. */
export function PrCurves({ models, initial }: { models: ModelResult[]; initial: string }) {
  const [focus, setFocus] = useState(initial);
  const data = (models[0]?.pr_curve ?? []).map((pt, i) => {
    const row: Record<string, number | null> = { recall: pt.recall };
    for (const m of models) row[m.name] = m.pr_curve[i]?.precision ?? null;
    return row;
  });
  // Grey lines first so the focused one is drawn on top.
  const ordered = [...models].sort((a, b) => Number(a.name === focus) - Number(b.name === focus));
  return (
    <div>
      <div role="group" aria-label="Model in focus" className="mb-3 flex flex-wrap gap-1.5">
        {models.map((m) => (
          <button
            key={m.name}
            type="button"
            aria-pressed={m.name === focus}
            onClick={() => setFocus(m.name)}
            className={cx(
              "h-7 rounded-ui border px-2.5 text-xs transition-colors duration-150",
              m.name === focus
                ? "border-accent bg-accent-soft font-medium text-accent"
                : "border-line bg-surface text-ink-2 hover:bg-sunken",
            )}
          >
            {m.name}
          </button>
        ))}
      </div>
      <div className="h-[300px]">
        <ResponsiveContainer>
          <LineChart data={data} margin={{ top: 6, right: 16, bottom: 18, left: -8 }}>
            <CartesianGrid stroke={CHART.line} />
            <XAxis
              dataKey="recall"
              type="number"
              domain={[0, 1]}
              ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]}
              tickFormatter={(v: number) => pct(v)}
              label={{ value: "Recall: share of fraud caught", position: "insideBottom", offset: -10, fontSize: 11, fill: DARK_GREY }}
              {...axis}
            />
            <YAxis domain={[0, 1]} ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]} tickFormatter={(v: number) => pct(v)} {...axis} axisLine={false} />
            <Tooltip
              contentStyle={CHART.tooltip}
              labelFormatter={(v) => `Recall ${pct(Number(v))}`}
              formatter={(v, name) => [v == null ? "n/a" : pct(Number(v), 1), `${String(name)} precision`]}
              itemSorter={(item) => (item.name === focus ? -1 : 1)}
            />
            {ordered.map((m) => (
              <Line
                key={m.name}
                dataKey={m.name}
                type="stepAfter"
                dot={false}
                isAnimationActive={false}
                stroke={m.name === focus ? CHART.accent : m.name === "Rule baseline" ? DARK_GREY : GREY}
                strokeWidth={m.name === focus ? 2.5 : 1.25}
                strokeDasharray={m.name === "Rule baseline" && m.name !== focus ? "4 3" : undefined}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-1 text-xs text-muted">
        Precision: share of held returns that are really fraud. Teal is {focus}; grey lines are the other models,
        dashed is the rule baseline. A curve further up and to the right is better.
      </p>
    </div>
  );
}

/** PR-AUC with its 95% bootstrap interval, drawn on a shared 0 to 1 track. */
export function IntervalBar({ m, min = 0.2, max = 0.9 }: { m: ModelResult; min?: number; max?: number }) {
  if (m.test_pr_auc == null) return null;
  const x = (v: number) => `${((Math.min(Math.max(v, min), max) - min) / (max - min)) * 100}%`;
  const lo = m.test_pr_auc_low ?? m.test_pr_auc;
  const hi = m.test_pr_auc_high ?? m.test_pr_auc;
  const colour = m.role === "winner" ? "bg-accent" : "bg-ink-2";
  return (
    <div className="relative h-4 w-full min-w-[140px]" title={`${f3(lo)} to ${f3(hi)}`}>
      <div className="absolute top-1/2 h-px w-full bg-line" />
      <div className={cx("absolute top-1/2 h-[3px] -translate-y-1/2 rounded-full opacity-40", colour)} style={{ left: x(lo), width: `calc(${x(hi)} - ${x(lo)})` }} />
      <div className={cx("absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full", colour)} style={{ left: x(m.test_pr_auc) }} />
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Tuning
// --------------------------------------------------------------------------------------

export function TuningChart({ model }: { model: ModelResult }) {
  const history = model.tuning?.history ?? [];
  const data = history.map((score, i) => ({ trial: i + 1, score, best: Math.max(...history.slice(0, i + 1)) }));
  return (
    <div className="h-[240px]">
      <ResponsiveContainer>
        <ComposedChart data={data} margin={{ top: 6, right: 16, bottom: 18, left: -4 }}>
          <CartesianGrid stroke={CHART.line} vertical={false} />
          <XAxis
            dataKey="trial"
            type="number"
            domain={[1, Math.max(history.length, 2)]}
            allowDecimals={false}
            label={{ value: "Optuna trial", position: "insideBottom", offset: -10, fontSize: 11, fill: DARK_GREY }}
            {...axis}
          />
          <YAxis domain={["auto", "auto"]} tickFormatter={(v: number) => v.toFixed(3)} {...axis} axisLine={false} width={52} />
          <Tooltip
            contentStyle={CHART.tooltip}
            labelFormatter={(v) => `Trial ${String(v)}`}
            formatter={(v, name) => [f3(Number(v)), name === "score" ? "This trial" : "Best so far"]}
          />
          <Scatter dataKey="score" fill={GREY} isAnimationActive={false} />
          <Line dataKey="best" type="stepAfter" stroke={CHART.accent} strokeWidth={2} dot={false} isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

export function HBar({
  label,
  value,
  max,
  text,
  colour = "bg-accent",
  mono = true,
  labelWidth = "minmax(0,13rem)",
}: {
  label: string;
  value: number;
  max: number;
  text: string;
  colour?: string;
  mono?: boolean;
  labelWidth?: string;
}) {
  return (
    <div className="grid items-center gap-3 py-[3px] text-[13px]" style={{ gridTemplateColumns: `${labelWidth} 1fr 4.5rem` }}>
      <span className={cx("truncate text-ink-2", mono && "font-mono text-xs")} title={label}>
        {label}
      </span>
      <div className="h-2.5 rounded-[2px] bg-sunken">
        <div className={cx("h-full rounded-[2px]", colour)} style={{ width: `${max > 0 ? (value / max) * 100 : 0}%` }} />
      </div>
      <span className="num text-right text-xs text-ink-2">{text}</span>
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Threshold
// --------------------------------------------------------------------------------------

export function ThresholdCostChart({ report }: { report: EvaluationReport }) {
  const top = Math.max(...report.threshold.valid.map((v) => v.total_cost), ...report.threshold.test.map((v) => v.total_cost), 1);
  const step = top > 40000 ? 10000 : 5000;
  const ticks = Array.from({ length: Math.ceil(top / step) + 1 }, (_, i) => i * step);
  const data = report.threshold.valid.map((v, i) => ({
    threshold: v.threshold,
    valid: v.total_cost,
    test: report.threshold.test[i]?.total_cost,
  }));
  return (
    <div className="h-[260px]">
      <ResponsiveContainer>
        <LineChart data={data} margin={{ top: 16, right: 16, bottom: 18, left: 8 }}>
          <CartesianGrid stroke={CHART.line} vertical={false} />
          <XAxis
            dataKey="threshold"
            type="number"
            domain={[0, 0.8]}
            ticks={[0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]}
            label={{ value: "Hold if fraud probability is at least", position: "insideBottom", offset: -10, fontSize: 11, fill: DARK_GREY }}
            {...axis}
          />
          <YAxis domain={[0, ticks[ticks.length - 1] ?? top]} ticks={ticks} tickFormatter={(v: number) => `R$${(v / 1000).toFixed(0)}k`} {...axis} axisLine={false} />
          <Tooltip
            contentStyle={CHART.tooltip}
            labelFormatter={(v) => `Threshold ${Number(v).toFixed(2)}`}
            formatter={(v, name) => [`R$${Math.round(Number(v)).toLocaleString("en-US")}`, name === "valid" ? "Validation months" : "Test months"]}
          />
          <Legend
            iconType="plainline"
            iconSize={14}
            wrapperStyle={{ fontSize: 12, paddingTop: 12 }}
            formatter={(v: string) => (v === "valid" ? "Validation months (where it was chosen)" : "Test months (checked once)")}
          />
          <ReferenceLine
            x={report.threshold.chosen}
            stroke={CHART.ink}
            strokeDasharray="3 3"
            label={{ value: `chosen ${report.threshold.chosen.toFixed(2)}`, position: "top", fontSize: 11, fill: CHART.ink }}
          />
          <Line dataKey="valid" stroke={CHART.accent} strokeWidth={2} dot={false} isAnimationActive={false} />
          <Line dataKey="test" stroke={DARK_GREY} strokeWidth={1.5} strokeDasharray="5 3" dot={false} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export function PrecisionRecallByThreshold({ report }: { report: EvaluationReport }) {
  const data = report.threshold.test.map((p) => ({ threshold: p.threshold, precision: p.precision, recall: p.recall, held: p.flag_rate }));
  return (
    <div className="h-[220px]">
      <ResponsiveContainer>
        <LineChart data={data} margin={{ top: 6, right: 16, bottom: 4, left: -8 }}>
          <CartesianGrid stroke={CHART.line} vertical={false} />
          <XAxis dataKey="threshold" type="number" domain={[0, 0.8]} ticks={[0, 0.2, 0.4, 0.6, 0.8]} {...axis} />
          <YAxis domain={[0, 1]} tickFormatter={(v: number) => pct(v)} {...axis} axisLine={false} />
          <Tooltip
            contentStyle={CHART.tooltip}
            labelFormatter={(v) => `Threshold ${Number(v).toFixed(2)}`}
            formatter={(v, name) => [pct(Number(v), 1), { precision: "Precision", recall: "Recall", held: "Returns held" }[String(name)] ?? String(name)]}
          />
          <Legend
            iconType="plainline"
            iconSize={14}
            wrapperStyle={{ fontSize: 12 }}
            formatter={(v: string) => ({ precision: "Precision", recall: "Recall (fraud caught)", held: "Returns held" })[v] ?? v}
          />
          <ReferenceLine x={report.threshold.chosen} stroke={CHART.ink} strokeDasharray="3 3" />
          <Line dataKey="recall" stroke={CHART.accent} strokeWidth={2} dot={false} isAnimationActive={false} />
          <Line dataKey="precision" stroke={DARK_GREY} strokeWidth={2} dot={false} isAnimationActive={false} />
          <Line dataKey="held" stroke={GREY} strokeWidth={1.5} strokeDasharray="4 3" dot={false} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

// --------------------------------------------------------------------------------------
// Calibration
// --------------------------------------------------------------------------------------

const MIN_BIN = 15;

export function ReliabilityChart({ before, after }: { before: CalibrationBin[]; after: CalibrationBin[] }) {
  const pts = (bins: CalibrationBin[]) =>
    bins.filter((b) => b.count >= MIN_BIN).map((b) => ({ x: b.mean_predicted, y: b.actual_rate, n: b.count }));
  return (
    <div className="h-[280px]">
      <ResponsiveContainer>
        <ComposedChart margin={{ top: 6, right: 16, bottom: 18, left: -8 }}>
          <CartesianGrid stroke={CHART.line} />
          <XAxis
            dataKey="x"
            type="number"
            domain={[0, 1]}
            ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]}
            tickFormatter={(v: number) => pct(v)}
            label={{ value: "Predicted fraud probability", position: "insideBottom", offset: -10, fontSize: 11, fill: DARK_GREY }}
            {...axis}
          />
          <YAxis dataKey="y" type="number" domain={[0, 1]} ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]} tickFormatter={(v: number) => pct(v)} {...axis} axisLine={false} />
          <Tooltip
            contentStyle={CHART.tooltip}
            formatter={(v, name) => [pct(Number(v), 1), name === "x" ? "Predicted" : name === "y" ? "Actually fraud" : String(name)]}
          />
          <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12, paddingTop: 12 }} />
          <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke={GREY} strokeDasharray="4 3" ifOverflow="hidden" />
          <Scatter name="Before calibration" data={pts(before)} fill={GREY} line={{ stroke: GREY }} isAnimationActive={false} />
          <Scatter name="After Platt scaling" data={pts(after)} fill={CHART.accent} line={{ stroke: CHART.accent, strokeWidth: 2 }} isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

/** How the winner's probabilities spread, as a share within each class so both shapes show. */
export function SeparationChart({ report }: { report: EvaluationReport }) {
  const fraudTotal = report.score_histogram.reduce((a, b) => a + b.fraud, 0) || 1;
  const honestTotal = report.score_histogram.reduce((a, b) => a + b.honest, 0) || 1;
  const rows = report.score_histogram.map((b) => ({ ...b, fraudShare: b.fraud / fraudTotal, honestShare: b.honest / honestTotal }));
  const max = Math.max(...rows.map((r) => Math.max(r.fraudShare, r.honestShare)), 0.01);
  return (
    <div>
      <div className="flex h-[180px] items-end gap-[2px] border-b border-line" role="img" aria-label="Distribution of fraud probability for honest and fraud test returns">
        {rows.map((r) => (
          <div key={r.low} className="flex h-full flex-1 items-end gap-px" title={`${pct(r.low)} to ${pct(r.high)}: ${r.honest} honest, ${r.fraud} fraud`}>
            <div className="flex-1 rounded-t-[2px] bg-line-strong" style={{ height: `${(r.honestShare / max) * 100}%` }} />
            <div className="flex-1 rounded-t-[2px] bg-high" style={{ height: `${(r.fraudShare / max) * 100}%` }} />
          </div>
        ))}
      </div>
      <div className="num mt-1 flex justify-between text-[11px] text-muted">
        <span>0%</span>
        <span>25%</span>
        <span>50%</span>
        <span>75%</span>
        <span>100%</span>
      </div>
      <div className="mt-2 flex gap-4 text-xs text-ink-2">
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-[2px] bg-line-strong" /> Honest returns ({honestTotal.toLocaleString("en-US")})
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-[2px] bg-high" /> Fraud returns ({fraudTotal.toLocaleString("en-US")})
        </span>
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------------------
// What the model learned
// --------------------------------------------------------------------------------------

/** Diverging bars around zero: orange pushes toward fraud, teal toward honest. */
export function DivergingBars({
  rows,
  max,
  format,
  labelWidth = "minmax(0,9rem)",
}: {
  rows: { label: string; value: number; hint?: string }[];
  max: number;
  format: (v: number) => string;
  labelWidth?: string;
}) {
  return (
    <div className="space-y-[3px]">
      {rows.map((r) => {
        const w = max > 0 ? (Math.abs(r.value) / max) * 50 : 0;
        return (
          <div key={r.label} className="grid items-center gap-2 text-xs" style={{ gridTemplateColumns: `${labelWidth} 1fr 3.5rem` }} title={r.hint}>
            <span className="truncate font-mono text-ink-2">{r.label}</span>
            <div className="relative h-3">
              <div className="absolute top-0 left-1/2 h-full w-px bg-line-strong" />
              <div
                className="absolute top-[2px] h-2 rounded-[2px]"
                style={{
                  background: r.value >= 0 ? UP : DOWN,
                  left: r.value >= 0 ? "50%" : `${50 - w}%`,
                  width: `${w}%`,
                }}
              />
            </div>
            <span className="num text-right text-ink-2">{format(r.value)}</span>
          </div>
        );
      })}
    </div>
  );
}

export function PatternCard({ pattern }: { pattern: FeaturePattern }) {
  const max = Math.max(...pattern.groups.map((g) => Math.abs(g.push)), 0.01);
  return (
    <div className="rounded-ui border border-line p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-2">
        <h4 className="font-mono text-[13px] font-medium break-all">{pattern.feature}</h4>
        <span className="num text-[11px] text-muted">mean |SHAP| {pattern.mean_abs_shap.toFixed(2)}</span>
      </div>
      <p className="mt-0.5 mb-3 text-[11px] text-muted">
        {pattern.kind === "number" ? "Value range (8 equal-count groups)" : "Value"} and its average push on the score, in log-odds
      </p>
      <DivergingBars
        rows={pattern.groups.slice(0, 10).map((g) => ({
          label: g.label,
          value: g.push,
          hint: `${g.label}: ${g.count} returns, average push ${g.push >= 0 ? "+" : ""}${g.push.toFixed(2)}`,
        }))}
        max={max}
        format={(v) => `${v >= 0 ? "+" : ""}${v.toFixed(2)}`}
      />
    </div>
  );
}
