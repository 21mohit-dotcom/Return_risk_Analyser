import { Search, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { useQueueCounts, useReviewQueue, useSummary, type QueueFilters } from "../api/hooks";
import type { CaseStatus, QueueSort } from "../api/types";
import { CaseDrawer } from "../components/CaseDrawer";
import { FacetBar } from "../components/FacetBar";
import { Pagination } from "../components/Pagination";
import { EmptyState, ErrorState, FullRow, SkeletonRows } from "../components/states";
import { clickableRow, td, tdNum, th, thNum } from "../components/table";
import { Button, DecisionChip, Input, PageHeader, Panel, ScoreChip, Select } from "../components/ui";
import { cx } from "../lib/cx";
import { formatCount, formatDate, formatMoney, formatMoneyRound, formatPercent, humanize } from "../lib/format";
import { isTyping } from "../lib/keys";

const COLS = 7;
const PAGE_SIZES = [25, 50, 100];

// The score facet's labels, as the API names them, mapped to a score range.
const SCORE_RANGES: Record<string, { min?: number; max?: number }> = {
  "90-100": { min: 90, max: 100 },
  "80-89": { min: 80, max: 89 },
  "up to 79": { max: 79 },
};

export function QueuePage() {
  // Every filter lives in the URL (?category=fashion&score=90-100&case=41), so a refresh
  // or a shared link opens exactly the same view, and the back button undoes a filter.
  const [params, setParams] = useSearchParams();
  const status = (params.get("status") as CaseStatus) || "open";
  const sort = (params.get("sort") as QueueSort) || "-score";
  const scoreRange = params.get("score") || undefined;
  const page = Number(params.get("page") || 1);
  const size = PAGE_SIZES.includes(Number(params.get("size"))) ? Number(params.get("size")) : 50;
  const caseId = params.get("case") ? Number(params.get("case")) : null;
  const q = params.get("q") ?? "";

  const filters: QueueFilters = useMemo(
    () => ({
      status,
      category: params.get("category") || undefined,
      reason: params.get("reason") || undefined,
      min_score: scoreRange ? SCORE_RANGES[scoreRange]?.min : undefined,
      max_score: scoreRange ? SCORE_RANGES[scoreRange]?.max : undefined,
      requested_from: params.get("from") || undefined,
      requested_to: params.get("to") || undefined,
      q: q || undefined,
    }),
    [params, status, scoreRange, q],
  );

  const queue = useReviewQueue(filters, sort, page, size);
  const counts = useQueueCounts(filters);
  const summary = useSummary();
  const items = useMemo(() => queue.data?.items ?? [], [queue.data]);

  const update = useCallback(
    (changes: Record<string, string | number | null>) => {
      setParams((current) => {
        const next = new URLSearchParams(current);
        for (const [key, value] of Object.entries(changes)) {
          if (value === null || value === "") next.delete(key);
          else next.set(key, String(value));
        }
        // A new filter starts again at page 1; opening a case or paging does not.
        if (!("page" in changes) && !("case" in changes)) next.delete("page");
        return next;
      });
    },
    [setParams],
  );

  // Search box: wait until typing pauses for 300 ms, then filter (one request, not one per key).
  const [search, setSearch] = useState(q);
  useEffect(() => {
    const timer = setTimeout(() => {
      if (search.trim() !== q) update({ q: search.trim() || null });
    }, 300);
    return () => clearTimeout(timer);
  }, [search, q, update]);

  // Keyboard: j/k move a cursor through the rows, Enter opens, [ and ] change page.
  // The cursor starts again at the top whenever the list itself changes.
  const listKey = JSON.stringify([page, size, filters, sort]);
  const [cursorState, setCursorState] = useState({ key: listKey, index: 0 });
  const cursor = cursorState.key === listKey ? cursorState.index : 0;
  const setCursor = useCallback(
    (next: number | ((current: number) => number)) =>
      setCursorState((s) => {
        const current = s.key === listKey ? s.index : 0;
        return { key: listKey, index: typeof next === "function" ? next(current) : next };
      }),
    [listKey],
  );
  const searchRef = useRef<HTMLInputElement>(null);
  const rowRefs = useRef<(HTMLTableRowElement | null)[]>([]);
  const last = Math.max(1, Math.ceil((queue.data?.total ?? 0) / size));
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "/") {
        e.preventDefault();
        searchRef.current?.focus();
      } else if (caseId !== null) {
        return; // while a case is open, the drawer owns the keys
      } else if (e.key === "j" || e.key === "ArrowDown") {
        e.preventDefault();
        setCursor((c) => Math.min(c + 1, items.length - 1));
      } else if (e.key === "k" || e.key === "ArrowUp") {
        e.preventDefault();
        setCursor((c) => Math.max(c - 1, 0));
      } else if (e.key === "o" || (e.key === "Enter" && !(e.target as HTMLElement).closest("button, a, tr"))) {
        // Enter on a focused button or link belongs to that control, not to the cursor.
        if (!items[cursor]) return;
        update({ case: items[cursor].id });
      } else if (e.key === "]" && page < last) {
        update({ page: page + 1 });
      } else if (e.key === "[" && page > 1) {
        update({ page: page - 1 });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [caseId, items, cursor, page, last, update, setCursor]);
  useEffect(() => {
    rowRefs.current[cursor]?.scrollIntoView({ block: "nearest" });
  }, [cursor]);

  // The case after the open one, so "decide" can move straight on to it.
  const openIndex = items.findIndex((c) => c.id === caseId);
  const nextCaseId = openIndex >= 0 ? (items[openIndex + 1]?.id ?? null) : null;
  const prevCaseId = openIndex > 0 ? (items[openIndex - 1]?.id ?? null) : null;

  const active = [
    filters.category && { key: "category", label: humanize(filters.category) },
    filters.reason && { key: "reason", label: humanize(filters.reason) },
    scoreRange && { key: "score", label: `Score ${scoreRange}` },
    filters.requested_from && { key: "from", label: `From ${formatDate(filters.requested_from)}` },
    filters.requested_to && { key: "to", label: `To ${formatDate(filters.requested_to)}` },
    q && { key: "q", label: `"${q}"` },
  ].filter(Boolean) as { key: string; label: string }[];

  function clearAll() {
    setSearch("");
    update({ category: null, reason: null, score: null, from: null, to: null, q: null });
  }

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
          <div role="tablist" aria-label="Case status" className="mr-1 flex rounded-ui border border-line-strong p-0.5">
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
          <div className="relative">
            <Search
              size={14}
              strokeWidth={1.75}
              className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-muted"
              aria-hidden="true"
            />
            <label htmlFor="queue-search" className="sr-only">
              Customer name or ID
            </label>
            <Input
              id="queue-search"
              ref={searchRef}
              type="search"
              placeholder="Customer name or ID   ( / )"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-60 pl-8"
            />
          </div>
          <label className="flex items-center gap-1.5 text-[13px] text-muted">
            Requested
            <Input
              type="date"
              aria-label="Requested from"
              className="num w-[136px] text-xs"
              min="2017-01-01"
              max="2018-12-31"
              value={filters.requested_from ?? ""}
              onChange={(e) => update({ from: e.target.value || null })}
            />
            to
            <Input
              type="date"
              aria-label="Requested to"
              className="num w-[136px] text-xs"
              min="2017-01-01"
              max="2018-12-31"
              value={filters.requested_to ?? ""}
              onChange={(e) => update({ to: e.target.value || null })}
            />
          </label>
          <div className="ml-auto flex items-center gap-2">
            <label className="text-[13px] text-muted" htmlFor="sort">
              Sort
            </label>
            <Select
              id="sort"
              value={sort}
              onChange={(e) => update({ sort: e.target.value === "-score" ? null : e.target.value })}
            >
              <option value="-score">Highest score</option>
              <option value="-refund">Largest refund</option>
              <option value="-requested">Newest request</option>
              <option value="requested">Oldest request</option>
            </Select>
          </div>
        </div>

        <FacetBar
          counts={counts.data}
          category={filters.category}
          reason={filters.reason}
          scoreRange={scoreRange}
          onCategory={(key) => update({ category: key })}
          onReason={(key) => update({ reason: key })}
          onScoreRange={(key) => update({ score: key })}
        />

        <div className="flex min-h-10 flex-wrap items-center gap-2 border-b border-line bg-page/60 px-3 py-2 text-[13px]">
          <span className="text-ink-2">
            {counts.data ? (
              <>
                <span className="num font-medium text-ink">{formatCount(counts.data.cases)}</span>{" "}
                {counts.data.cases === 1 ? "case" : "cases"} ·{" "}
                <span className="num">{formatMoneyRound(counts.data.refund_amount)}</span> in refunds
              </>
            ) : (
              <span className="skeleton inline-block h-3 w-40 align-middle" />
            )}
          </span>
          {active.map((f) => (
            <button
              key={f.key}
              type="button"
              onClick={() => {
                if (f.key === "q") setSearch("");
                update({ [f.key]: null });
              }}
              className="inline-flex items-center gap-1 rounded-[3px] border border-line-strong bg-surface px-1.5 py-0.5 text-xs text-ink-2 hover:border-ink-2/40 hover:text-ink"
              aria-label={`Remove filter ${f.label}`}
            >
              {f.label}
              <X size={12} strokeWidth={1.75} aria-hidden="true" />
            </button>
          ))}
          {active.length > 1 && (
            <button type="button" onClick={clearAll} className="text-xs text-accent hover:underline">
              Clear all
            </button>
          )}
          <label className="ml-auto flex items-center gap-1.5 text-xs text-muted">
            Rows per page
            <Select
              aria-label="Rows per page"
              value={size}
              onChange={(e) => update({ size: e.target.value === "50" ? null : e.target.value })}
              className="h-7 text-xs"
            >
              {PAGE_SIZES.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </Select>
          </label>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead className="sticky top-0 z-[1] border-b border-line bg-surface">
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
                  <EmptyQueue status={status} filtered={active.length > 0} onClear={clearAll} />
                </FullRow>
              )}
              {items.map((c, i) => (
                <tr
                  key={c.id}
                  ref={(el) => {
                    rowRefs.current[i] = el;
                  }}
                  tabIndex={0}
                  aria-selected={c.id === caseId}
                  className={cx(
                    clickableRow,
                    c.id === caseId && "bg-accent-soft hover:bg-accent-soft",
                    i === cursor && c.id !== caseId && "bg-sunken",
                    i === cursor && "shadow-[inset_2px_0_0_var(--color-accent)]",
                  )}
                  onClick={() => {
                    setCursor(i);
                    update({ case: c.id });
                  }}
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
          <Pagination page={page} size={size} total={queue.data.total} onPage={(p) => update({ page: p })} />
        )}
      </Panel>

      <ShortcutHints />

      <CaseDrawer
        caseId={caseId}
        nextCaseId={nextCaseId}
        prevCaseId={prevCaseId}
        onOpen={(id) => {
          const i = items.findIndex((c) => c.id === id);
          if (i >= 0) setCursor(i);
          update({ case: id });
        }}
        onClose={() => update({ case: null })}
      />
    </>
  );
}

function ShortcutHints() {
  const keys: [string, string][] = [
    ["j k", "move"],
    ["Enter", "open"],
    ["[ ]", "page"],
    ["/", "search"],
    ["f", "fraud"],
    ["l", "legit"],
    ["n p", "next or previous case"],
    ["Esc", "close"],
  ];
  return (
    <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" aria-label="Keyboard shortcuts">
      {keys.map(([key, what]) => (
        <span key={key}>
          <kbd className="num mr-1 rounded-[3px] border border-line-strong bg-surface px-1 text-[11px] text-ink-2">
            {key}
          </kbd>
          {what}
        </span>
      ))}
    </p>
  );
}

function EmptyQueue({ status, filtered, onClear }: { status: CaseStatus; filtered: boolean; onClear: () => void }) {
  if (filtered)
    return (
      <EmptyState title="No cases match these filters">
        <Button className="mt-2" onClick={onClear}>
          Clear filters
        </Button>
      </EmptyState>
    );
  if (status === "open")
    return (
      <EmptyState title="Nothing is waiting for review">
        Returns scored above 70 are held here. If the database is new, run the demo setup from the README to score
        the 2018 returns.
      </EmptyState>
    );
  return <EmptyState title="No decided cases yet">Decisions you make on open cases show up here.</EmptyState>;
}
