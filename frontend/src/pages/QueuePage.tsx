import { useSearchParams } from "react-router";
import { useCategories, useReviewQueue, useSummary } from "../api/hooks";
import type { CaseStatus, QueueSort } from "../api/types";
import { CaseDrawer } from "../components/CaseDrawer";
import { Pagination } from "../components/Pagination";
import { EmptyState, ErrorState, FullRow, SkeletonRows } from "../components/states";
import { clickableRow, td, tdNum, th, thNum } from "../components/table";
import { DecisionChip, PageHeader, Panel, ScoreChip, Select } from "../components/ui";
import { formatCount, formatDate, formatMoney, formatMoneyRound, formatPercent, humanize } from "../lib/format";

const PAGE_SIZE = 25;
const COLS = 7;

export function QueuePage() {
  // Filters live in the URL (?status=open&page=2&case=41), so a refresh or a
  // shared link opens exactly the same view.
  const [params, setParams] = useSearchParams();
  const status = (params.get("status") as CaseStatus) || "open";
  const sort = (params.get("sort") as QueueSort) || "-score";
  const category = params.get("category") || undefined;
  const minScore = params.get("min") ? Number(params.get("min")) : undefined;
  const page = Number(params.get("page") || 1);
  const caseId = params.get("case") ? Number(params.get("case")) : null;

  const queue = useReviewQueue({ status, sort, category, min_score: minScore, page, size: PAGE_SIZE });
  const summary = useSummary();
  const categories = useCategories();

  function update(changes: Record<string, string | number | null>) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value === null || value === "") next.delete(key);
      else next.set(key, String(value));
    }
    // Changing a filter goes back to page 1; opening a case or paging does not.
    if (!("page" in changes) && !("case" in changes)) next.delete("page");
    setParams(next);
  }

  const items = queue.data?.items ?? [];

  return (
    <>
      <PageHeader title="Review queue" />

      <div className="mb-6 flex flex-wrap items-end gap-x-10 gap-y-3">
        <div>
          <p className="num text-[40px] leading-none font-medium tracking-[-0.02em]">
            {summary.data ? formatCount(summary.data.open_review_cases) : <span className="text-muted">...</span>}
          </p>
          <p className="mt-1.5 text-[13px] text-muted">returns held, waiting for a decision</p>
        </div>
        {summary.data && (
          <dl className="flex gap-8 pb-1 text-[13px]">
            <div>
              <dt className="text-muted">Refunds on hold</dt>
              <dd className="num mt-0.5 text-base">{formatMoneyRound(summary.data.refund_at_risk)}</dd>
            </div>
            <div>
              <dt className="text-muted" title="Share of decided cases that analysts confirmed as fraud">
                Confirmed fraud rate
              </dt>
              <dd className="mt-0.5 text-base">
                {summary.data.review_precision === null ? (
                  <span className="text-[13px] text-muted">No decisions yet</span>
                ) : (
                  <>
                    <span className="num">{formatPercent(summary.data.review_precision)}</span>
                    <span className="ml-1.5 text-xs text-muted">
                      of {formatCount(summary.data.confirmed_fraud + summary.data.confirmed_legit)} decided
                    </span>
                  </>
                )}
              </dd>
            </div>
          </dl>
        )}
      </div>

      <Panel>
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2.5">
          <div role="tablist" aria-label="Case status" className="mr-2 flex rounded-ui border border-line-strong p-0.5">
            {(["open", "decided", "all"] as const).map((s) => (
              <button
                key={s}
                role="tab"
                type="button"
                aria-selected={status === s}
                onClick={() => update({ status: s === "open" ? null : s })}
                className={
                  status === s
                    ? "rounded-[4px] bg-ink px-2.5 py-1 text-[13px] font-medium text-white"
                    : "rounded-[4px] px-2.5 py-1 text-[13px] text-ink-2 transition-colors duration-150 hover:bg-sunken"
                }
              >
                {humanize(s)}
              </button>
            ))}
          </div>
          <label className="sr-only" htmlFor="category">
            Category
          </label>
          <Select id="category" value={category ?? ""} onChange={(e) => update({ category: e.target.value })}>
            <option value="">All categories</option>
            {categories.data?.map((c) => (
              <option key={c.category_group} value={c.category_group}>
                {humanize(c.category_group)}
              </option>
            ))}
          </Select>
          <label className="sr-only" htmlFor="min">
            Minimum score
          </label>
          <Select id="min" value={minScore ?? ""} onChange={(e) => update({ min: e.target.value })}>
            <option value="">Any score</option>
            <option value="80">Score 80+</option>
            <option value="90">Score 90+</option>
          </Select>
          <label className="ml-auto text-[13px] text-muted" htmlFor="sort">
            Sort
          </label>
          <Select id="sort" value={sort} onChange={(e) => update({ sort: e.target.value === "-score" ? null : e.target.value })}>
            <option value="-score">Highest score</option>
            <option value="-refund">Largest refund</option>
            <option value="created">Oldest first</option>
          </Select>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead className="border-b border-line bg-page/60">
              <tr>
                <th className={th}>Score</th>
                <th className={th}>Customer</th>
                <th className={th}>Category</th>
                <th className={th}>Customer's reason</th>
                <th className={thNum}>Refund</th>
                <th className={th}>Requested</th>
                <th className={th}>Decision</th>
              </tr>
            </thead>
            <tbody className={queue.isPlaceholderData ? "opacity-60" : undefined}>
              {queue.isPending && <SkeletonRows cols={COLS} />}
              {queue.isError && (
                <FullRow cols={COLS}>
                  <ErrorState error={queue.error} onRetry={() => void queue.refetch()} />
                </FullRow>
              )}
              {queue.isSuccess && items.length === 0 && (
                <FullRow cols={COLS}>
                  <EmptyQueue status={status} filtered={Boolean(category || minScore)} />
                </FullRow>
              )}
              {items.map((c) => (
                <tr
                  key={c.id}
                  tabIndex={0}
                  aria-selected={c.id === caseId}
                  className={`${clickableRow} ${c.id === caseId ? "bg-accent-soft hover:bg-accent-soft" : ""}`}
                  onClick={() => update({ case: c.id })}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      update({ case: c.id });
                    }
                  }}
                >
                  <td className={td}>
                    <ScoreChip score={c.score} band={c.band} />
                  </td>
                  <td className={`${td} max-w-[220px]`}>
                    <div className="truncate font-medium">{c.customer_name}</div>
                    <div className="num text-xs text-muted">#{c.customer_id}</div>
                  </td>
                  <td className={td}>{humanize(c.category_group)}</td>
                  <td className={`${td} max-w-[280px]`}>
                    <div>{humanize(c.reason)}</div>
                    <div className="truncate text-xs text-muted" title={c.reason_text}>
                      {c.reason_text ? `"${c.reason_text}"` : "No text"}
                    </div>
                  </td>
                  <td className={tdNum}>{formatMoney(c.refund_amount)}</td>
                  <td className={`${td} num whitespace-nowrap text-ink-2`}>{formatDate(c.requested_at)}</td>
                  <td className={td}>
                    <DecisionChip decision={c.decision} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {queue.data && queue.data.total > 0 && (
          <Pagination page={page} size={PAGE_SIZE} total={queue.data.total} onPage={(p) => update({ page: p })} />
        )}
      </Panel>

      <CaseDrawer caseId={caseId} onClose={() => update({ case: null })} />
    </>
  );
}

function EmptyQueue({ status, filtered }: { status: CaseStatus; filtered: boolean }) {
  if (filtered) return <EmptyState title="No cases match these filters">Clear the category or score filter.</EmptyState>;
  if (status === "open")
    return (
      <EmptyState title="Nothing is waiting for review">
        Returns scored above 70 are held here. If the database is new, run the demo setup from the README to score
        the 2018 returns.
      </EmptyState>
    );
  return <EmptyState title="No decided cases yet">Decisions you make on open cases show up here.</EmptyState>;
}
