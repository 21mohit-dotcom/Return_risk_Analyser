import type { QueueCounts, QueueFacet } from "../api/types";
import { cx } from "../lib/cx";
import { formatCount, formatMoneyRound, humanize } from "../lib/format";

interface Props {
  counts: QueueCounts | undefined;
  category?: string;
  reason?: string;
  scoreRange?: string;
  onCategory: (key: string | null) => void;
  onReason: (key: string | null) => void;
  onScoreRange: (key: string | null) => void;
}

/**
 * The queue split three ways, with a count on every option. Clicking one narrows the
 * table to it (click again to undo), so an analyst works one slice at a time
 * ("fashion, size issue, 90+") instead of paging through everything.
 */
export function FacetBar({ counts, category, reason, scoreRange, onCategory, onReason, onScoreRange }: Props) {
  return (
    <div className="grid gap-x-6 gap-y-3 border-b border-line px-3 py-3 lg:grid-cols-[1.3fr_1.3fr_1fr]">
      <FacetGroup label="Category" facets={counts?.by_category} selected={category} onPick={onCategory} />
      <FacetGroup label="Customer's reason" facets={counts?.by_reason} selected={reason} onPick={onReason} />
      <FacetGroup label="Score" facets={counts?.by_score} selected={scoreRange} onPick={onScoreRange} raw />
    </div>
  );
}

function FacetGroup({
  label,
  facets,
  selected,
  onPick,
  raw = false,
}: {
  label: string;
  facets: QueueFacet[] | undefined;
  selected?: string;
  onPick: (key: string | null) => void;
  raw?: boolean;
}) {
  return (
    <fieldset>
      <legend className="mb-1.5 text-xs font-medium text-muted">{label}</legend>
      <div className="flex flex-wrap gap-x-1.5 gap-y-2.5">
        {!facets &&
          Array.from({ length: 4 }, (_, i) => <span key={i} className="skeleton h-7 w-24" aria-hidden="true" />)}
        {facets?.length === 0 && <span className="text-xs text-muted">None</span>}
        {facets?.map((f) => {
          const active = selected === f.key;
          return (
            <button
              key={f.key}
              type="button"
              aria-pressed={active}
              onClick={() => onPick(active ? null : f.key)}
              title={`${formatCount(f.cases)} cases, ${formatMoneyRound(f.refund_amount)} held`}
              className={cx(
                "inline-flex h-7 items-center gap-1.5 rounded-ui border px-2 text-[13px] pressable [--edge:2px]",
                active
                  ? "border-accent bg-accent-soft text-ink"
                  : "border-line-strong bg-surface text-ink-2 hover:border-ink-2/40 hover:text-ink",
              )}
            >
              {raw ? f.key : humanize(f.key)}
              <span className={cx("num text-xs", active ? "text-accent" : "text-muted")}>{formatCount(f.cases)}</span>
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}
