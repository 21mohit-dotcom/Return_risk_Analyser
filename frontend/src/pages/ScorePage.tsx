import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { useCompareRequest, useScore } from "../api/hooks";
import type { ReturnReason, ScoreRequest, ScoreResponse } from "../api/types";
import { ModelComparisonTable } from "../components/ModelComparison";
import { BandLabel, Button, Field, Input, PageHeader, Panel, Select } from "../components/ui";
import { describeAction, formatPercent, humanize, readableReason } from "../lib/format";

const REASONS: ReturnReason[] = ["changed_mind", "size_issue", "defective", "not_as_described", "wrong_item"];

/** Calls POST /score/return the same way a shop's checkout would, to show the API live. */
export function ScorePage() {
  const score = useScore();
  const compare = useCompareRequest();
  const [form, setForm] = useState({
    customer_id: "9274",
    order_id: "329dc72939ca5ca51023e9e8b2d4ca78",
    item_seq: "1",
    reason: "changed_mind" as ReturnReason,
    reason_text: "dont want",
    requested_at: "2018-08-30T10:00",
  });
  const [dryRun, setDryRun] = useState(true);
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));

  function body(): ScoreRequest {
    return {
      customer_id: Number(form.customer_id),
      order_id: form.order_id.trim(),
      item_seq: Number(form.item_seq) || 1,
      reason: form.reason,
      reason_text: form.reason_text,
      requested_at: form.requested_at ? `${form.requested_at}:00Z` : null,
    };
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    compare.reset();
    score.mutate({ dryRun, body: body() });
  }

  return (
    <>
      <PageHeader title="Try a score" />
      <p className="-mt-3 mb-5 max-w-2xl text-[13px] text-muted">
        This sends a return request to the scoring API exactly as a shop's checkout would. With "Dry run" on, nothing
        is saved. The demo data covers 2017 to 2018, so set the request date in that range.
      </p>
      <div className="grid items-start gap-6 lg:grid-cols-[400px_1fr]">
        <Panel className="p-5">
          <form onSubmit={onSubmit} className="flex flex-col gap-4">
            <div className="grid grid-cols-[1fr_80px] gap-3">
              <Field label="Customer ID" htmlFor="customer_id">
                <Input id="customer_id" inputMode="numeric" className="num" value={form.customer_id} onChange={set("customer_id")} />
              </Field>
              <Field label="Item no." htmlFor="item_seq">
                <Input id="item_seq" inputMode="numeric" className="num" value={form.item_seq} onChange={set("item_seq")} />
              </Field>
            </div>
            <Field label="Order ID" htmlFor="order_id">
              <Input id="order_id" className="num text-xs" value={form.order_id} onChange={set("order_id")} />
            </Field>
            <Field label="Reason picked" htmlFor="reason">
              <Select id="reason" value={form.reason} onChange={set("reason")}>
                {REASONS.map((r) => (
                  <option key={r} value={r}>
                    {humanize(r)}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="What the customer typed" htmlFor="reason_text">
              <Input id="reason_text" value={form.reason_text} onChange={set("reason_text")} maxLength={500} />
            </Field>
            <Field label="Requested at (UTC)" htmlFor="requested_at">
              <Input id="requested_at" type="datetime-local" className="num" value={form.requested_at} onChange={set("requested_at")} />
            </Field>
            <label className="flex items-center gap-2 text-[13px]">
              <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} className="size-4 accent-accent" />
              Dry run (do not save the return)
            </label>
            <Button type="submit" variant="primary" disabled={score.isPending} className="h-9">
              {score.isPending ? "Scoring..." : "Score this return"}
            </Button>
            <Button
              disabled={compare.isPending}
              onClick={() => compare.mutate(body())}
              title="Runs every trained model and the rules on this return. Never saves anything."
            >
              {compare.isPending ? "Comparing..." : "Compare all models"}
            </Button>
          </form>
        </Panel>

        <div className="flex flex-col gap-6">
          <Panel className="min-h-[200px] p-5">
            {score.isIdle && (
              <p className="text-[13px] text-muted">The score, the action and the reasons appear here.</p>
            )}
            {score.isError && (
              <div role="alert">
                <p className="font-medium text-high">The API refused this request</p>
                <p className="mt-1 text-[13px]">{score.error.message}</p>
              </div>
            )}
            {score.data && <Result r={score.data} />}
          </Panel>
          {(compare.data || compare.isError || compare.isPending) && (
            <Panel className="p-5">
              <h2 className="mb-1 font-medium">What would each model say?</h2>
              <p className="mb-4 text-xs text-muted">
                Every model from the training race, plus the rule baseline, on the same return. Nothing is saved.
              </p>
              {compare.isPending && <div className="skeleton h-40 w-full" aria-hidden="true" />}
              {compare.isError && (
                <p role="alert" className="text-[13px] text-high">
                  {compare.error.message}
                </p>
              )}
              {compare.data && <ModelComparisonTable data={compare.data} />}
            </Panel>
          )}
        </div>
      </div>
    </>
  );
}

function Result({ r }: { r: ScoreResponse }) {
  return (
    <div>
      <div className="flex items-center gap-3">
        <span className="num text-[40px] leading-none font-medium">{r.score}</span>
        <BandLabel band={r.band} />
      </div>
      <p className="mt-2 font-medium">{describeAction(r.action)}</p>
      <ol className="mt-4 flex flex-col gap-1.5 text-[13px]">
        {r.reasons.map((reason, i) => (
          <li key={reason} className="flex gap-3">
            <span className="num w-4 text-muted">{i + 1}</span>
            {readableReason(reason)}
          </li>
        ))}
      </ol>
      <dl className="mt-5 grid grid-cols-[150px_1fr] gap-y-1.5 border-t border-line pt-4 text-[13px]">
        <dt className="text-muted">Fraud probability</dt>
        <dd className="num">{formatPercent(r.fraud_probability, 1)}</dd>
        <dt className="text-muted">Scored by</dt>
        <dd>
          {r.scorer === "model" ? "Model" : "Rule fallback"} <span className="num text-xs text-muted">{r.model_version}</span>
        </dd>
        <dt className="text-muted">API time</dt>
        <dd className="num">{r.latency_ms.toFixed(1)} ms</dd>
        <dt className="text-muted">Saved</dt>
        <dd>
          {r.dry_run ? (
            "No (dry run)"
          ) : r.review_case_id ? (
            <Link to={`/queue?case=${r.review_case_id}`} className="text-accent hover:underline">
              Yes, held as case {r.review_case_id}
            </Link>
          ) : (
            `Yes, return #${r.return_id}`
          )}
        </dd>
      </dl>
    </div>
  );
}
