import type { Comparison } from "../api/types";
import { cx } from "../lib/cx";
import { formatPercent } from "../lib/format";
import { BandLabel } from "./ui";

/**
 * Every model's view of the same return, one row each, production model first.
 * The bar is the fraud probability; the tick on it is that model's own hold
 * threshold, so you can see at a glance which models would hold the return.
 */
export function ModelComparisonTable({ data, compact = false }: { data: Comparison; compact?: boolean }) {
  if (data.opinions.length === 0) {
    return <p className="text-[13px] text-muted">{data.note ?? "No models to compare."}</p>;
  }
  const holding = data.opinions.filter((o) => o.would_hold).length;
  return (
    <div>
      <p className="mb-3 text-[13px] text-ink-2">
        <span className="num font-medium text-ink">{holding}</span> of{" "}
        <span className="num">{data.opinions.length}</span> would hold this return.
      </p>
      <table className="w-full text-[13px]">
        <thead>
          <tr className="border-b border-line text-left text-xs text-muted">
            <th className="py-1.5 pr-2 font-medium">Model</th>
            <th className="w-[38%] py-1.5 pr-2 font-medium">Fraud probability</th>
            <th className="py-1.5 pr-2 text-right font-medium">Score</th>
            {!compact && <th className="py-1.5 pr-2 text-right font-medium">Test PR-AUC</th>}
            <th className="py-1.5 font-medium">Would</th>
          </tr>
        </thead>
        <tbody>
          {data.opinions.map((o) => (
            <tr key={o.model} className={cx("border-b border-line last:border-0", o.is_production && "bg-accent-soft/60")}>
              <td className="py-2 pr-2">
                <div className="font-medium">{o.model}</div>
                {o.is_production && <div className="text-[11px] text-accent">In production</div>}
              </td>
              <td className="py-2 pr-2">
                {o.fraud_probability === null ? (
                  <span className="text-xs text-muted">Points, not a probability</span>
                ) : (
                  <div className="flex items-center gap-2">
                    <div className="relative h-2 flex-1 rounded-r-[2px] bg-sunken" aria-hidden="true">
                      <div
                        className={cx("h-2 rounded-r-[2px]", o.is_production ? "bg-accent" : "bg-ink-2/45")}
                        style={{ width: `${o.fraud_probability * 100}%` }}
                      />
                      {o.threshold !== null && (
                        <div
                          className="absolute -top-1 h-4 w-px bg-ink"
                          style={{ left: `${o.threshold * 100}%` }}
                          title={`Hold threshold ${formatPercent(o.threshold)}`}
                        />
                      )}
                    </div>
                    <span className="num w-12 text-right">
                      {o.fraud_probability < 0.001 ? "<0.1%" : formatPercent(o.fraud_probability, 1)}
                    </span>
                  </div>
                )}
              </td>
              <td className="num py-2 pr-2 text-right">{o.score}</td>
              {!compact && (
                <td className="num py-2 pr-2 text-right text-ink-2">
                  {o.test_pr_auc === null ? "n/a" : o.test_pr_auc.toFixed(2)}
                </td>
              )}
              <td className="py-2">
                {o.would_hold ? <BandLabel band="high" text="Hold" /> : <BandLabel band={o.band} text="Pass" />}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-muted">
        The black tick is each model's own hold threshold, chosen in training to cost the least money. Only the
        production model decides; the others show how much the choice of model matters.
        {data.note && ` ${data.note}`}
      </p>
    </div>
  );
}
