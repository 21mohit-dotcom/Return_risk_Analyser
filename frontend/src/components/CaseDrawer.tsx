import { ChevronDown, ChevronUp, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useDecide, useReturn, useReturnComparison, useReviewCase } from "../api/hooks";
import type { Decision, ReviewCase } from "../api/types";
import { describeAction, formatDate, formatDateTime, formatMoney, formatPercent, humanize, readableReason } from "../lib/format";
import { cx } from "../lib/cx";
import { isTyping } from "../lib/keys";
import { ModelComparisonTable } from "./ModelComparison";
import { ErrorState } from "./states";
import { Button, DecisionChip } from "./ui";

const AUTO_NEXT_KEY = "returnguard.autoNext";

interface DrawerProps {
  caseId: number | null;
  /** The cases above and below in the current list, for n / p and auto-advance. */
  nextCaseId?: number | null;
  prevCaseId?: number | null;
  onOpen?: (caseId: number) => void;
  onClose: () => void;
}

/**
 * The case side panel. It slides over the right of the queue instead of opening a
 * new page, so the analyst keeps their place in the list. Esc closes it.
 */
export function CaseDrawer({ caseId, nextCaseId = null, prevCaseId = null, onOpen, onClose }: DrawerProps) {
  const panelRef = useRef<HTMLDivElement>(null);
  const reviewCase = useReviewCase(caseId);
  const [autoNext, setAutoNext] = useState(() => localStorage.getItem(AUTO_NEXT_KEY) !== "off");

  useEffect(() => {
    if (caseId === null) return;
    panelRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (isTyping(e) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "n" && nextCaseId !== null) onOpen?.(nextCaseId);
      if (e.key === "p" && prevCaseId !== null) onOpen?.(prevCaseId);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [caseId, nextCaseId, prevCaseId, onOpen, onClose]);

  function toggleAutoNext(value: boolean) {
    setAutoNext(value);
    localStorage.setItem(AUTO_NEXT_KEY, value ? "on" : "off");
  }

  function afterDecision() {
    if (autoNext && nextCaseId !== null) onOpen?.(nextCaseId);
  }

  if (caseId === null) return null;

  return (
    <div
      ref={panelRef}
      tabIndex={-1}
      role="dialog"
      aria-labelledby="case-title"
      className="drawer fixed inset-y-0 right-0 z-20 flex w-full max-w-[460px] flex-col border-l border-line bg-surface shadow-[-8px_0_24px_-12px_rgb(0_0_0/0.18)] focus:outline-none"
    >
      <div className="flex h-12 shrink-0 items-center justify-between border-b border-line px-5">
        <h2 id="case-title" className="font-semibold">
          Case <span className="num">{caseId}</span>
        </h2>
        <div className="flex items-center gap-1">
          {onOpen && (
            <>
              <Button
                variant="ghost"
                aria-label="Previous case (p)"
                title="Previous case (p)"
                disabled={prevCaseId === null}
                onClick={() => prevCaseId !== null && onOpen(prevCaseId)}
                className="px-2"
              >
                <ChevronUp size={16} strokeWidth={1.75} />
              </Button>
              <Button
                variant="ghost"
                aria-label="Next case (n)"
                title="Next case (n)"
                disabled={nextCaseId === null}
                onClick={() => nextCaseId !== null && onOpen(nextCaseId)}
                className="px-2"
              >
                <ChevronDown size={16} strokeWidth={1.75} />
              </Button>
            </>
          )}
          <Button variant="ghost" aria-label="Close case (Esc)" title="Close (Esc)" onClick={onClose} className="px-2">
            <X size={16} strokeWidth={1.75} />
          </Button>
        </div>
      </div>
      {reviewCase.isPending && <DrawerSkeleton />}
      {reviewCase.isError && <ErrorState error={reviewCase.error} onRetry={() => void reviewCase.refetch()} />}
      {reviewCase.data && (
        <CaseBody
          key={reviewCase.data.id}
          c={reviewCase.data}
          autoNext={onOpen ? autoNext : undefined}
          onAutoNext={toggleAutoNext}
          onDecided={afterDecision}
        />
      )}
    </div>
  );
}

const BAND_TEXT = { high: "text-high", medium: "text-medium", low: "text-low" } as const;

function CaseBody({
  c,
  autoNext,
  onAutoNext,
  onDecided,
}: {
  c: ReviewCase;
  autoNext?: boolean;
  onAutoNext: (value: boolean) => void;
  onDecided: () => void;
}) {
  const detail = useReturn(c.return_id);
  const [compareOpen, setCompareOpen] = useState(false);
  const comparison = useReturnComparison(c.return_id, compareOpen);
  const latest = detail.data?.scores.at(-1);
  const bandWord = { high: "High risk", medium: "Medium risk", low: "Low risk" }[c.band];

  return (
    <>
      <div className="flex-1 overflow-y-auto">
        <section className="border-b border-line px-5 py-5">
          <div className="flex items-baseline gap-3">
            <span className={cx("num text-[40px] leading-none font-medium", BAND_TEXT[c.band])}>{c.score}</span>
            <span className="text-sm font-medium">{bandWord}</span>
          </div>
          <p className="mt-2 text-[13px] text-muted">
            {latest ? (
              <>
                Fraud probability <span className="num text-ink">{formatPercent(latest.fraud_probability, 1)}</span>
                {" · "}scored by {latest.scorer === "rules" ? "rule fallback" : "model"}{" "}
                <span className="num">{latest.model_version}</span>
              </>
            ) : (
              <span className="skeleton inline-block h-3 w-64" />
            )}
          </p>
        </section>

        <section className="border-b border-line px-5 py-5">
          <h3 className="mb-3 text-xs font-medium tracking-wide text-muted uppercase">Why it was held</h3>
          {c.reasons.length === 0 ? (
            <p className="text-[13px] text-muted">The scorer gave no reasons for this score.</p>
          ) : (
            <ol className="flex flex-col gap-2">
              {c.reasons.map((reason, i) => (
                <li key={reason} className="flex gap-3 text-[13px]">
                  <span className="num w-4 shrink-0 text-muted">{i + 1}</span>
                  <span>{readableReason(reason)}</span>
                </li>
              ))}
            </ol>
          )}
          <p className="mt-3 text-xs text-muted">
            Strongest first. Each reason is a model input that pushed this score up (SHAP values).
          </p>
        </section>

        <section className="border-b border-line px-5 py-5">
          <h3 className="mb-3 text-xs font-medium tracking-wide text-muted uppercase">The return</h3>
          <dl className="grid grid-cols-[130px_1fr] gap-x-3 gap-y-2 text-[13px]">
            <dt className="text-muted">Customer</dt>
            <dd>
              <Link to={`/customers/${c.customer_id}`} className="font-medium text-accent underline-offset-2 hover:underline">
                {c.customer_name}
              </Link>
              <span className="num ml-1.5 text-xs text-muted">#{c.customer_id}</span>
            </dd>
            <dt className="text-muted">Refund asked</dt>
            <dd className="num">{formatMoney(c.refund_amount)}</dd>
            <dt className="text-muted">Reason</dt>
            <dd>
              {humanize(c.reason)}
              {c.reason_text && <div className="mt-0.5 text-muted">"{c.reason_text}"</div>}
            </dd>
            <dt className="text-muted">Category</dt>
            <dd>{detail.data ? humanize(detail.data.category) : humanize(c.category_group)}</dd>
            <dt className="text-muted">Requested</dt>
            <dd className="num">{formatDateTime(c.requested_at)}</dd>
            {detail.data && (
              <>
                <dt className="text-muted">After delivery</dt>
                <dd className="num">
                  {detail.data.days_to_return} {detail.data.days_to_return === 1 ? "day" : "days"}
                </dd>
                <dt className="text-muted">Order</dt>
                <dd className="num truncate text-xs leading-5" title={detail.data.order_id}>
                  {detail.data.order_id}
                </dd>
                <dt className="text-muted">Inspection</dt>
                <dd>{detail.data.inspection_result ? humanize(detail.data.inspection_result) : "Not inspected yet"}</dd>
              </>
            )}
            <dt className="text-muted">Held since</dt>
            <dd className="num">{formatDate(c.created_at)}</dd>
          </dl>
        </section>

        <details
          className="border-b border-line px-5 py-4"
          onToggle={(e) => setCompareOpen((e.target as HTMLDetailsElement).open)}
        >
          <summary className="cursor-pointer text-[13px] font-medium text-ink-2 select-none hover:text-ink">
            Compare all models on this return
          </summary>
          <div className="mt-3">
            {comparison.isPending && <div className="skeleton h-24 w-full" aria-hidden="true" />}
            {comparison.isError && <ErrorState error={comparison.error} onRetry={() => void comparison.refetch()} />}
            {comparison.data && <ModelComparisonTable data={comparison.data} compact />}
          </div>
        </details>

        {detail.data?.features && (
          <details className="group px-5 py-4">
            <summary className="cursor-pointer text-[13px] font-medium text-ink-2 select-none hover:text-ink">
              Model inputs for this score ({Object.keys(detail.data.features).length})
            </summary>
            <table className="mt-3 w-full text-xs">
              <tbody>
                {Object.entries(detail.data.features).map(([name, value]) => (
                  <tr key={name} className="border-b border-line last:border-0">
                    <td className="py-1.5 pr-3 text-muted">{name}</td>
                    <td className="num py-1.5 text-right">{formatFeature(value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        )}
        {latest && (
          <p className="px-5 pb-5 text-xs text-muted">
            Suggested action: {describeAction(latest.action)}. Scored {formatDateTime(latest.scored_at)}.
          </p>
        )}
      </div>

      <DecisionPanel c={c} autoNext={autoNext} onAutoNext={onAutoNext} onDecided={onDecided} />
    </>
  );
}

function DecisionPanel({
  c,
  autoNext,
  onAutoNext,
  onDecided,
}: {
  c: ReviewCase;
  autoNext?: boolean;
  onAutoNext: (value: boolean) => void;
  onDecided: () => void;
}) {
  const decide = useDecide();
  const [notes, setNotes] = useState("");
  const isOpen = c.status === "open";

  // f = fraud, l = legit, unless the analyst is typing a note.
  useEffect(() => {
    if (!isOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e) || e.metaKey || e.ctrlKey || e.altKey || decide.isPending) return;
      if (e.key === "f" || e.key === "l") {
        e.preventDefault();
        decide.mutate(
          { caseId: c.id, decision: e.key === "f" ? "fraud" : "legit", notes },
          { onSuccess: onDecided },
        );
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOpen, c.id, notes, decide, onDecided]);

  if (!isOpen) {
    return (
      <footer className="shrink-0 border-t border-line bg-page px-5 py-4 text-[13px]">
        <div className="flex items-center gap-2">
          <DecisionChip decision={c.decision} />
          <span className="text-muted">
            {c.decision === "fraud" ? "Refund refused" : "Refund approved"}
            {c.decided_at && ` on ${formatDateTime(c.decided_at)}`}
          </span>
        </div>
        {c.notes && <p className="mt-2 whitespace-pre-wrap">{c.notes}</p>}
      </footer>
    );
  }

  const submit = (decision: Decision) =>
    decide.mutate({ caseId: c.id, decision, notes }, { onSuccess: onDecided });

  return (
    <footer className="shrink-0 border-t border-line bg-page px-5 py-4">
      <label htmlFor="notes" className="text-xs font-medium text-ink-2">
        Notes <span className="font-normal text-muted">(optional, saved with the decision)</span>
      </label>
      <textarea
        id="notes"
        rows={2}
        maxLength={2000}
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        placeholder="What did you check?"
        className="mt-1 w-full resize-none rounded-ui border border-line-strong bg-surface px-2.5 py-2 text-[13px] placeholder:text-muted focus:border-accent focus:outline-none"
      />
      {decide.isError && (
        <p role="alert" className="mt-2 text-[13px] text-high">
          {decide.error.message}
        </p>
      )}
      <div className="mt-3 flex gap-2">
        <Button variant="danger" className="flex-1" disabled={decide.isPending} onClick={() => submit("fraud")}>
          Fraud: refuse refund <kbd className="num ml-1 text-[11px] opacity-70">f</kbd>
        </Button>
        <Button variant="primary" className="flex-1" disabled={decide.isPending} onClick={() => submit("legit")}>
          Legit: approve refund <kbd className="num ml-1 text-[11px] opacity-70">l</kbd>
        </Button>
      </div>
      {autoNext !== undefined && (
        <label className="mt-2.5 flex items-center gap-2 text-xs text-muted">
          <input
            type="checkbox"
            checked={autoNext}
            onChange={(e) => onAutoNext(e.target.checked)}
            className="size-3.5 accent-accent"
          />
          Open the next case after deciding
        </label>
      )}
    </footer>
  );
}

function formatFeature(value: unknown): string {
  if (value === null || value === undefined) return "blank";
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : value.toFixed(3);
  return String(value);
}

function DrawerSkeleton() {
  return (
    <div className="flex flex-col gap-4 px-5 py-5" aria-hidden="true">
      <div className="skeleton h-10 w-24" />
      <div className="skeleton h-3 w-3/4" />
      <div className="skeleton mt-4 h-3 w-1/2" />
      <div className="skeleton h-3 w-2/3" />
      <div className="skeleton h-3 w-1/2" />
    </div>
  );
}
