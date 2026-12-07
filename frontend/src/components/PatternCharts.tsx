// The "risk patterns" charts on the Analytics page. Each answers one question,
// written as its title. Colours: teal for risk measures, the band colours only
// where the chart is about bands.
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useCategoryReasons, useGroupStats, useScoreDistribution, useTrends } from "../api/hooks";
import type { CategoryReasonCell, GroupStat } from "../api/types";
import { CHART } from "../lib/chart";
import { formatCount, formatDate, formatMoneyRound, formatPercent, humanize } from "../lib/format";
import { ErrorState } from "./states";
import { Panel } from "./ui";

function ChartPanel({
  title,
  subtitle,
  className,
  children,
}: {
  title: string;
  subtitle: string;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <Panel className={className}>
      <div className="px-5 pt-5 pb-3">
        <h3 className="font-medium">{title}</h3>
        <p className="mt-0.5 text-xs text-muted">{subtitle}</p>
      </div>
      {children}
    </Panel>
  );
}

const MIN_SCORED = 5; // fewer scored returns than this: too few to trust a percentage

/** Category x reason grid: one shade of teal, darker = larger high-risk share. */
export function CategoryReasonHeatmap() {
  const grid = useCategoryReasons();
  const cells = grid.data ?? [];
  const categories = [...new Set(cells.map((c) => c.category_group))];
  const reasons = [...new Set(cells.map((c) => c.reason))];
  const lookup = new Map(cells.map((c) => [`${c.category_group}|${c.reason}`, c]));
  const max = Math.max(0.0001, ...cells.filter((c) => c.scored >= MIN_SCORED).map((c) => c.high_risk_rate ?? 0));

  return (
    <ChartPanel
      title="Where do category and stated reason combine into risk?"
      subtitle={`Share of scored returns that came out high risk. Darker is riskier. Cells with fewer than ${MIN_SCORED} scored returns are left blank.`}
    >
      {grid.isError && <ErrorState error={grid.error} onRetry={() => void grid.refetch()} />}
      {grid.isPending && <div className="skeleton mx-5 mb-5 h-48" aria-hidden="true" />}
      {cells.length > 0 && (
        <div className="overflow-x-auto px-5 pb-5">
          <table className="w-full border-separate border-spacing-[3px] text-[13px]">
            <thead>
              <tr>
                <th className="text-left text-xs font-medium text-muted">Category</th>
                {reasons.map((r) => (
                  <th key={r} className="px-1 text-center text-xs font-medium text-muted">
                    {humanize(r)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {categories.map((g) => (
                <tr key={g}>
                  <th scope="row" className="pr-3 text-left font-normal whitespace-nowrap">
                    {humanize(g)}
                  </th>
                  {reasons.map((r) => (
                    <HeatCell key={r} cell={lookup.get(`${g}|${r}`)} max={max} />
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </ChartPanel>
  );
}

function HeatCell({ cell, max }: { cell: CategoryReasonCell | undefined; max: number }) {
  if (!cell || cell.scored < MIN_SCORED || cell.high_risk_rate === null) {
    return (
      <td className="h-12 rounded-[3px] bg-sunken text-center text-xs text-muted" title="Too few scored returns">
        {cell ? <span className="num">n={cell.scored}</span> : ""}
      </td>
    );
  }
  const strength = cell.high_risk_rate / max; // 0..1
  const dark = strength > 0.55;
  return (
    <td
      className="h-12 rounded-[3px] text-center"
      style={{ background: `color-mix(in oklab, #0f766e ${Math.round(8 + strength * 82)}%, #ffffff)` }}
      title={`${humanize(cell.category_group)}, ${humanize(cell.reason)}: ${cell.high_risk} of ${cell.scored} scored returns high risk`}
    >
      <div className={`num font-medium ${dark ? "text-white" : "text-ink"}`}>{formatPercent(cell.high_risk_rate)}</div>
      <div className={`num text-[11px] ${dark ? "text-white/80" : "text-muted"}`}>n={cell.scored}</div>
    </td>
  );
}

const BAND_FILL = { low: "#7a9a4a", medium: "#c98a2b", high: "#b42318" } as const;

export function ScoreDistribution() {
  const dist = useScoreDistribution();
  const data = (dist.data ?? []).map((b) => ({
    range: `${b.start}-${b.end}`,
    returns: b.returns,
    band: b.start >= 70 ? "high" : b.start >= 40 ? "medium" : "low",
  }));
  return (
    <ChartPanel
      title="How are the scores spread?"
      subtitle="Latest score of every scored return, in ranges of 10. Most returns are clearly safe; held ones pile up at the top."
    >
      <div className="h-[240px] px-3 pb-4">
        {dist.isError ? (
          <ErrorState error={dist.error} onRetry={() => void dist.refetch()} />
        ) : dist.isPending ? (
          <div className="skeleton h-full w-full" aria-hidden="true" />
        ) : (
          <ResponsiveContainer>
            <BarChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: -12 }} barCategoryGap={3}>
              <CartesianGrid vertical={false} stroke={CHART.line} />
              <XAxis dataKey="range" tick={CHART.tick} tickLine={false} axisLine={{ stroke: CHART.line }} interval={0} />
              <YAxis tick={CHART.tick} tickLine={false} axisLine={false} allowDecimals={false} />
              <Tooltip contentStyle={CHART.tooltip} cursor={{ fill: "#efefec" }} formatter={(v) => [formatCount(Number(v)), "Returns"]} />
              <Bar dataKey="returns" radius={[3, 3, 0, 0]} isAnimationActive={false}>
                {data.map((d) => (
                  <Cell key={d.range} fill={BAND_FILL[d.band as keyof typeof BAND_FILL]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
      <p className="flex gap-4 px-5 pb-4 text-xs text-ink-2">
        {(["low", "medium", "high"] as const).map((b) => (
          <span key={b} className="flex items-center gap-1.5">
            <span className="inline-block size-2.5 rounded-[2px]" style={{ background: BAND_FILL[b] }} />
            {humanize(b)} {b === "low" ? "(0 to 40)" : b === "medium" ? "(41 to 70)" : "(71 to 100)"}
          </span>
        ))}
      </p>
    </ChartPanel>
  );
}

export function ReturnSpeedChart() {
  const speed = useGroupStats("return-speed");
  const data = (speed.data ?? []).map((g) => ({ ...g, rate: g.high_risk_rate ?? 0 }));
  return (
    <ChartPanel
      title="Do fast returns carry more risk?"
      subtitle="High-risk share by days between delivery and the return request."
    >
      <div className="h-[240px] px-3 pb-4">
        {speed.isError ? (
          <ErrorState error={speed.error} onRetry={() => void speed.refetch()} />
        ) : speed.isPending ? (
          <div className="skeleton h-full w-full" aria-hidden="true" />
        ) : (
          <ResponsiveContainer>
            <BarChart data={data} margin={{ top: 16, right: 8, bottom: 0, left: -12 }}>
              <CartesianGrid vertical={false} stroke={CHART.line} />
              <XAxis dataKey="key" tick={CHART.tick} tickLine={false} axisLine={{ stroke: CHART.line }} interval={0} />
              <YAxis tick={CHART.tick} tickLine={false} axisLine={false} tickFormatter={(v: number) => formatPercent(v)} />
              <Tooltip
                contentStyle={CHART.tooltip}
                cursor={{ fill: "#efefec" }}
                formatter={(v, _n, item) => {
                  const g = (item as { payload: GroupStat }).payload;
                  return [`${formatPercent(Number(v), 1)} (${g.high_risk} of ${g.scored})`, "High risk"];
                }}
              />
              <Bar
                dataKey="rate"
                fill={CHART.accent}
                radius={[3, 3, 0, 0]}
                isAnimationActive={false}
                label={{ position: "top", fontSize: 11, fill: "#45453f", formatter: (v: unknown) => formatPercent(Number(v)) }}
              />
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
    </ChartPanel>
  );
}

export function ReasonTable() {
  const reasons = useGroupStats("reasons");
  const rows = [...(reasons.data ?? [])].sort((a, b) => (b.high_risk_rate ?? 0) - (a.high_risk_rate ?? 0));
  const max = Math.max(0.0001, ...rows.map((r) => r.high_risk_rate ?? 0));
  return (
    <ChartPanel title="Which stated reasons carry the most risk?" subtitle="The reason the customer picked when asking to return.">
      {reasons.isError && <ErrorState error={reasons.error} onRetry={() => void reasons.refetch()} />}
      {rows.length > 0 && (
        <table className="w-full text-[13px]">
          <thead className="border-y border-line bg-page/60">
            <tr>
              <th className="px-3 py-2 text-left text-xs font-medium text-muted">Reason</th>
              <th className="w-[42%] px-3 py-2 text-left text-xs font-medium text-muted">High-risk share</th>
              <th className="px-3 py-2 text-right text-xs font-medium text-muted">Returns</th>
              <th className="px-3 py-2 text-right text-xs font-medium text-muted">Refunds</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} className="border-b border-line last:border-0">
                <td className="px-3 py-2.5">{humanize(r.key)}</td>
                <td className="px-3 py-2.5">
                  <div className="flex items-center gap-2">
                    <div className="h-2 flex-1 rounded-r-[2px] bg-sunken">
                      <div className="h-2 rounded-r-[2px] bg-accent" style={{ width: `${((r.high_risk_rate ?? 0) / max) * 100}%` }} />
                    </div>
                    <span className="num w-10 text-right">{formatPercent(r.high_risk_rate)}</span>
                  </div>
                </td>
                <td className="num px-3 py-2.5 text-right">{formatCount(r.returns)}</td>
                <td className="num px-3 py-2.5 text-right">{formatMoneyRound(r.refund_amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </ChartPanel>
  );
}

/** One small chart per category, same scale, so the shapes can be compared. */
export function CategoryTrends({ categories }: { categories: string[] }) {
  return (
    <ChartPanel
      title="How does each category's volume and risk move over time?"
      subtitle="Returns per month in each category; the teal part was scored high risk (scoring starts June 2018)."
      className="lg:col-span-2"
    >
      <div className="grid gap-x-6 gap-y-5 px-5 pb-5 sm:grid-cols-2 xl:grid-cols-3">
        {categories.map((c) => (
          <CategoryMiniTrend key={c} category={c} />
        ))}
      </div>
    </ChartPanel>
  );
}

function CategoryMiniTrend({ category }: { category: string }) {
  const trends = useTrends("month", category);
  const data = (trends.data ?? []).map((p) => ({
    period: p.period,
    "High risk": p.high_risk,
    "Not high risk": p.returns - p.high_risk,
  }));
  const total = (trends.data ?? []).reduce((n, p) => n + p.returns, 0);
  const high = (trends.data ?? []).reduce((n, p) => n + p.high_risk, 0);
  return (
    <div>
      <div className="flex items-baseline justify-between text-[13px]">
        <span className="font-medium">{humanize(category)}</span>
        <span className="num text-xs text-muted">
          {formatCount(total)} returns · {formatCount(high)} high
        </span>
      </div>
      <div className="mt-1 h-[90px]">
        {trends.isPending ? (
          <div className="skeleton h-full w-full" aria-hidden="true" />
        ) : (
          <ResponsiveContainer>
            <BarChart data={data} margin={{ top: 2, right: 0, bottom: 0, left: 0 }} barCategoryGap={1}>
              <XAxis dataKey="period" hide />
              <YAxis hide />
              <Tooltip
                contentStyle={CHART.tooltip}
                labelFormatter={(v) => formatDate(String(v)).split(" ").slice(1).join(" ")}
                cursor={{ fill: "#efefec" }}
              />
              <Bar dataKey="High risk" stackId="r" fill={CHART.accent} isAnimationActive={false} />
              <Bar dataKey="Not high risk" stackId="r" fill={CHART.grey} radius={[2, 2, 0, 0]} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  );
}
