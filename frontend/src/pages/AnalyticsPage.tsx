import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useCategories, useSummary, useTrends } from "../api/hooks";
import {
  CategoryReasonHeatmap,
  CategoryTrends,
  ReasonTable,
  ReturnSpeedChart,
  ScoreDistribution,
} from "../components/PatternCharts";
import { ErrorState } from "../components/states";
import { row, td, tdNum, th, thNum } from "../components/table";
import { PageHeader, Panel, Select } from "../components/ui";
import { CHART } from "../lib/chart";
import { formatCount, formatDate, formatMoneyRound, formatPercent, humanize } from "../lib/format";

type Granularity = "week" | "month";

export function AnalyticsPage() {
  const summary = useSummary();
  const categories = useCategories();
  const categoryNames = (categories.data ?? []).map((c) => c.category_group);
  const s = summary.data;

  return (
    <>
      <PageHeader title="Analytics" />
      {summary.isError && (
        <Panel className="mb-6">
          <ErrorState error={summary.error} onRetry={() => void summary.refetch()} />
        </Panel>
      )}
      <dl className="mb-6 grid grid-cols-2 gap-x-8 gap-y-4 border-y border-line py-4 sm:grid-cols-3 lg:grid-cols-6">
        <Figure label="Returns in the data" value={s && formatCount(s.total_returns)} />
        <Figure label="Scored by the model or rules" value={s && formatCount(s.scored_returns)} />
        <Figure label="Customers now high risk" value={s && formatCount(s.high_risk_customers)} />
        <Figure label="Average return ratio" value={s && formatPercent(s.avg_return_ratio, 1)} />
        <Figure label="Refunds on hold" value={s && formatMoneyRound(s.refund_at_risk)} />
        <Figure
          label="Scored by rule fallback"
          value={s && formatPercent(s.rules_fallback_share, 1)}
          hint="Share of scores made by the backup rules because the model was not loaded"
        />
      </dl>

      <div className="grid gap-6 xl:grid-cols-[3fr_2fr]">
        <TrendPanel />
        <CategoryPanel />
      </div>

      <h2 className="mt-10 mb-1 text-base font-semibold">Risk patterns</h2>
      <p className="mb-4 text-[13px] text-muted">
        Where risk concentrates, so you know which slices of the review queue to work first.
      </p>
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="lg:col-span-2">
          <CategoryReasonHeatmap />
        </div>
        <ScoreDistribution />
        <ReturnSpeedChart />
        <ReasonTable />
        <CategoryRefunds />
        <CategoryTrends categories={categoryNames} />
      </div>

      {s && (
        <Panel className="mt-6 p-5">
          <h2 className="font-medium">Do analysts agree with the model?</h2>
          {s.confirmed_fraud + s.confirmed_legit === 0 ? (
            <p className="mt-2 text-[13px] text-muted">
              No decisions yet. Open the review queue and mark a few held returns as fraud or legit; the share
              confirmed as fraud appears here.
            </p>
          ) : (
            <p className="mt-2 text-[13px] text-ink-2">
              Of <span className="num">{formatCount(s.confirmed_fraud + s.confirmed_legit)}</span> held returns
              decided, analysts confirmed <span className="num font-medium text-ink">{formatCount(s.confirmed_fraud)}</span>{" "}
              as fraud (<span className="num">{formatPercent(s.review_precision)}</span>). Each decision is saved as a
              training label for the next model.
            </p>
          )}
        </Panel>
      )}
    </>
  );
}

function Figure({ label, value, hint }: { label: string; value: string | undefined; hint?: string }) {
  return (
    <div title={hint}>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="num mt-1 text-lg">{value ?? <span className="skeleton inline-block h-4 w-16 align-middle" />}</dd>
    </div>
  );
}

function TrendPanel() {
  const [granularity, setGranularity] = useState<Granularity>("month");
  const trends = useTrends(granularity);
  const data = (trends.data ?? []).map((p) => ({
    period: p.period,
    "High risk": p.high_risk,
    "Not high risk": p.returns - p.high_risk,
  }));
  const label = (iso: string) =>
    granularity === "month" ? formatDate(iso).split(" ").slice(1).join(" ") : formatDate(iso);

  return (
    <Panel className="p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="font-medium">Are high-risk returns rising?</h2>
          <p className="mt-0.5 text-xs text-muted">
            Returns per {granularity}. Only returns from June 2018 on were scored, so earlier bars have no high-risk
            part.
          </p>
        </div>
        <label htmlFor="granularity" className="sr-only">
          Group by
        </label>
        <Select id="granularity" value={granularity} onChange={(e) => setGranularity(e.target.value as Granularity)}>
          <option value="month">By month</option>
          <option value="week">By week</option>
        </Select>
      </div>
      <div className="mt-4 h-[280px]">
        {trends.isError ? (
          <ErrorState error={trends.error} onRetry={() => void trends.refetch()} />
        ) : trends.isPending ? (
          <div className="skeleton h-full w-full" aria-hidden="true" />
        ) : (
          <ResponsiveContainer>
            <BarChart data={data} margin={{ top: 4, right: 20, bottom: 0, left: -12 }} barCategoryGap={granularity === "week" ? 1 : 4}>
              <CartesianGrid vertical={false} stroke={CHART.line} />
              <XAxis dataKey="period" tickFormatter={label} tick={CHART.tick} tickLine={false} axisLine={{ stroke: CHART.line }} minTickGap={24} />
              <YAxis tick={CHART.tick} tickLine={false} axisLine={false} allowDecimals={false} />
              <Tooltip labelFormatter={(v) => label(String(v))} contentStyle={CHART.tooltip} cursor={{ fill: "#efefec" }} />
              <Legend
                iconType="square"
                iconSize={10}
                wrapperStyle={{ fontSize: 12 }}
                formatter={(value: string) => <span style={{ color: "#45453f" }}>{value}</span>}
              />
              <Bar dataKey="High risk" stackId="r" fill={CHART.accent} stroke="#fff" strokeWidth={1} isAnimationActive={false} />
              <Bar dataKey="Not high risk" stackId="r" fill={CHART.grey} stroke="#fff" strokeWidth={1} radius={[3, 3, 0, 0]} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
    </Panel>
  );
}

function CategoryPanel() {
  const categories = useCategories();
  const rows = (categories.data ?? [])
    .filter((c) => c.scored > 0)
    .sort((a, b) => (b.high_risk_rate ?? 0) - (a.high_risk_rate ?? 0));
  const max = Math.max(0.0001, ...rows.map((r) => r.high_risk_rate ?? 0));

  return (
    <Panel>
      <div className="px-5 pt-5 pb-3">
        <h2 className="font-medium">Which categories carry the most risk?</h2>
        <p className="mt-0.5 text-xs text-muted">Share of scored returns that came out high risk.</p>
      </div>
      {categories.isError && <ErrorState error={categories.error} onRetry={() => void categories.refetch()} />}
      {categories.isSuccess && rows.length === 0 && (
        <p className="px-5 pb-5 text-[13px] text-muted">Nothing has been scored yet.</p>
      )}
      {rows.length > 0 && (
        <table className="w-full text-[13px]">
          <thead className="border-y border-line bg-page/60">
            <tr>
              <th className={th}>Category</th>
              <th className={`${th} w-[45%]`}>High-risk share</th>
              <th className={thNum}>Scored</th>
              <th className={thNum}>Avg score</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.category_group} className={row}>
                <td className={td}>{humanize(c.category_group)}</td>
                <td className={td}>
                  <div className="flex items-center gap-2">
                    <div className="h-2 flex-1 rounded-r-[2px] bg-sunken">
                      <div
                        className="h-2 rounded-r-[2px] bg-accent"
                        style={{ width: `${((c.high_risk_rate ?? 0) / max) * 100}%` }}
                      />
                    </div>
                    <span className="num w-10 text-right">{formatPercent(c.high_risk_rate)}</span>
                  </div>
                </td>
                <td className={tdNum}>{formatCount(c.scored)}</td>
                <td className={tdNum}>{c.avg_score === null ? "n/a" : c.avg_score.toFixed(0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

function CategoryRefunds() {
  const categories = useCategories();
  const rows = [...(categories.data ?? [])].sort((a, b) => b.refund_amount - a.refund_amount);
  const data = rows.map((c) => ({ name: humanize(c.category_group), refunds: c.refund_amount }));
  return (
    <Panel>
      <div className="px-5 pt-5 pb-3">
        <h3 className="font-medium">Where does the refund money go?</h3>
        <p className="mt-0.5 text-xs text-muted">Total refunds asked for, per category, all returns.</p>
      </div>
      <div className="h-[240px] px-3 pb-4">
        {categories.isPending ? (
          <div className="skeleton h-full w-full" aria-hidden="true" />
        ) : (
          <ResponsiveContainer>
            <BarChart data={data} layout="vertical" margin={{ top: 0, right: 64, bottom: 0, left: 8 }}>
              <XAxis type="number" hide />
              <YAxis type="category" dataKey="name" tick={{ ...CHART.tick, fontFamily: "IBM Plex Sans, sans-serif", fontSize: 12 }} tickLine={false} axisLine={false} width={84} />
              <Tooltip contentStyle={CHART.tooltip} cursor={{ fill: "#efefec" }} formatter={(v) => [formatMoneyRound(Number(v)), "Refunds"]} />
              <Bar
                dataKey="refunds"
                fill={CHART.accent}
                radius={[0, 3, 3, 0]}
                barSize={18}
                isAnimationActive={false}
                label={{ position: "right", fontSize: 11, fill: "#45453f", formatter: (v: unknown) => formatMoneyRound(Number(v)) }}
              />
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
    </Panel>
  );
}
