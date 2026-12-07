import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router";
import { Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useCustomer } from "../api/hooks";
import type { CustomerDetail } from "../api/types";
import { EmptyState, ErrorState } from "../components/states";
import { row, td, tdNum, th, thNum } from "../components/table";
import { cx } from "../lib/cx";
import { PageHeader, Panel, ScoreChip } from "../components/ui";
import { CHART } from "../lib/chart";
import { formatCount, formatDate, formatMoney, formatPercent, humanize, titleCase } from "../lib/format";

export function CustomerPage() {
  const id = Number(useParams().id);
  const customer = useCustomer(id);

  return (
    <>
      <Link to="/customers" className="mb-3 inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink">
        <ArrowLeft size={14} strokeWidth={1.75} aria-hidden="true" /> Customers
      </Link>
      {customer.isPending && (
        <div aria-hidden="true" className="flex flex-col gap-3">
          <div className="skeleton h-6 w-64" />
          <div className="skeleton h-3 w-96" />
          <div className="skeleton mt-4 h-40 w-full" />
        </div>
      )}
      {customer.isError && (
        <Panel>
          <ErrorState error={customer.error} onRetry={() => void customer.refetch()} />
        </Panel>
      )}
      {customer.data && <CustomerView c={customer.data} />}
    </>
  );
}

function CustomerView({ c }: { c: CustomerDetail }) {
  const flags = [
    { label: "High-risk returns", value: c.flags.high_risk_returns },
    { label: "Confirmed fraud", value: c.flags.confirmed_fraud_cases },
    { label: "Failed inspections", value: c.flags.failed_inspections },
    { label: "Vague reasons", value: c.flags.vague_reason_returns },
  ];
  const history = c.score_history.map((s) => ({ at: s.scored_at.slice(0, 10), score: s.score }));

  return (
    <>
      <PageHeader title={c.name}>
        <ScoreChip score={c.latest_score} band={c.latest_band} />
      </PageHeader>
      <p className="-mt-3 mb-6 text-[13px] text-muted">
        <span className="num">#{c.id}</span> · {c.email} · {titleCase(c.city)}, {c.state.toUpperCase()} · customer since{" "}
        {formatDate(c.signup_date)} · pays by {humanize(c.payment_pref)}
      </p>

      <div className="mb-6 grid gap-6 lg:grid-cols-[1fr_360px]">
        <Panel className="p-5">
          <dl className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-4">
            <Stat label="Orders" value={formatCount(c.orders_count)} />
            <Stat label="Returns" value={`${formatCount(c.returns_count)}`} sub={`${formatPercent(c.return_ratio)} of orders`} />
            <Stat label="Refunded" value={formatMoney(c.refund_total)} />
            <Stat label="Highest score" value={c.max_score === null ? "n/a" : String(c.max_score)} />
          </dl>
          <ul className="mt-5 flex flex-wrap gap-2 border-t border-line pt-4">
            {flags.map((f) => (
              <li
                key={f.label}
                className={cx(
                  "rounded-[3px] border px-2 py-1 text-xs",
                  f.value > 0 ? "border-high/30 bg-high-soft text-high" : "border-line text-muted",
                )}
              >
                {f.label} <span className="num ml-1 font-medium">{f.value}</span>
              </li>
            ))}
          </ul>
        </Panel>

        <Panel className="p-5">
          <h2 className="text-[13px] font-medium">Has this customer's score been rising?</h2>
          {history.length < 2 ? (
            <p className="mt-3 text-[13px] text-muted">
              {history.length === 0 ? "Never scored." : "Scored once, so there is no trend yet."}
            </p>
          ) : (
            <div className="mt-2 h-[120px]">
              <ResponsiveContainer>
                <LineChart data={history} margin={{ top: 8, right: 8, bottom: 0, left: -24 }}>
                  <XAxis dataKey="at" tick={CHART.tick} tickLine={false} axisLine={{ stroke: CHART.line }} minTickGap={40} />
                  <YAxis domain={[0, 100]} ticks={[0, 70, 100]} tick={CHART.tick} tickLine={false} axisLine={false} />
                  <ReferenceLine y={70} stroke={CHART.high} strokeDasharray="3 3" />
                  <Tooltip contentStyle={CHART.tooltip} />
                  <Line dataKey="score" stroke={CHART.accent} strokeWidth={1.75} dot={{ r: 2.5 }} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
          {history.length >= 2 && (
            <p className="mt-1 text-xs text-muted">Dashed line: the hold-for-review threshold (70).</p>
          )}
        </Panel>
      </div>

      <Panel>
        <h2 className="border-b border-line px-4 py-3 font-medium">
          Returns <span className="num ml-1 text-muted">{c.returns.length}</span>
        </h2>
        {c.returns.length === 0 ? (
          <EmptyState title="This customer has never returned anything" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-[13px]">
              <thead className="border-b border-line bg-page/60">
                <tr>
                  <th className={th}>Score</th>
                  <th className={th}>Requested</th>
                  <th className={th}>Category</th>
                  <th className={th}>Reason</th>
                  <th className={thNum}>Days after delivery</th>
                  <th className={thNum}>Refund</th>
                  <th className={th}>Inspection</th>
                  <th className={th}>Status</th>
                </tr>
              </thead>
              <tbody>
                {c.returns.map((r) => (
                  <tr key={r.id} className={row}>
                    <td className={td}>
                      <ScoreChip score={r.latest_score} band={r.latest_band} />
                    </td>
                    <td className={`${td} num whitespace-nowrap`}>{formatDate(r.requested_at)}</td>
                    <td className={td}>{humanize(r.category)}</td>
                    <td className={`${td} max-w-[260px]`}>
                      <div>{humanize(r.reason)}</div>
                      {r.reason_text && <div className="truncate text-xs text-muted">"{r.reason_text}"</div>}
                    </td>
                    <td className={tdNum}>{r.days_to_return}</td>
                    <td className={tdNum}>{formatMoney(r.refund_amount)}</td>
                    <td className={td}>{r.inspection_result ? humanize(r.inspection_result) : <span className="text-muted">None</span>}</td>
                    <td className={td}>{humanize(r.status)}</td>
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

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="num mt-1 text-lg">{value}</dd>
      {sub && <dd className="text-xs text-muted">{sub}</dd>}
    </div>
  );
}
