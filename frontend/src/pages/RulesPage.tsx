import { useState } from "react";
import { useRules, useUpdateRule } from "../api/hooks";
import type { Rule } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { EmptyState, ErrorState, FullRow, SkeletonRows } from "../components/states";
import { row, td, th, thNum } from "../components/table";
import { Button, Input, PageHeader, Panel } from "../components/ui";

export function RulesPage() {
  const rules = useRules();
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";

  return (
    <>
      <PageHeader title="Fallback rules" />
      <p className="-mt-3 mb-5 max-w-2xl text-[13px] text-muted">
        If the model cannot be loaded, returns are scored by these rules instead: each rule that matches adds its
        weight, capped at 100. They are also the baseline the model is measured against (rules PR-AUC 0.36, model
        0.70).{" "}
        {isAdmin ? "You can change weights and switch rules off." : "Only admins can change them."}
      </p>
      <Panel>
        <table className="w-full text-[13px]">
          <thead className="border-b border-line bg-page/60">
            <tr>
              <th className={th}>Rule</th>
              <th className={th}>What it checks</th>
              <th className={thNum}>Weight</th>
              <th className={th}>Status</th>
              {isAdmin && <th className={th}><span className="sr-only">Save</span></th>}
            </tr>
          </thead>
          <tbody>
            {rules.isPending && <SkeletonRows rows={6} cols={isAdmin ? 5 : 4} />}
            {rules.isError && (
              <FullRow cols={5}>
                <ErrorState error={rules.error} onRetry={() => void rules.refetch()} />
              </FullRow>
            )}
            {rules.isSuccess && rules.data.length === 0 && (
              <FullRow cols={5}>
                <EmptyState title="No rules in the database">Run the demo setup to load them.</EmptyState>
              </FullRow>
            )}
            {rules.data?.map((r) => (isAdmin ? <EditableRule key={`${r.id}-${r.weight}-${r.enabled}`} rule={r} /> : <ReadRule key={r.id} rule={r} />))}
          </tbody>
        </table>
      </Panel>
    </>
  );
}

function ReadRule({ rule }: { rule: Rule }) {
  return (
    <tr className={row}>
      <td className={`${td} num text-xs`}>{rule.name}</td>
      <td className={td}>{rule.description}</td>
      <td className={`${td} num text-right`}>{rule.weight}</td>
      <td className={td}>{rule.enabled ? "On" : <span className="text-muted">Off</span>}</td>
    </tr>
  );
}

function EditableRule({ rule }: { rule: Rule }) {
  const update = useUpdateRule();
  const [weight, setWeight] = useState(String(rule.weight));
  const [enabled, setEnabled] = useState(rule.enabled);
  const parsed = Number(weight);
  const valid = weight !== "" && Number.isInteger(parsed) && parsed >= 0 && parsed <= 100;
  const dirty = parsed !== rule.weight || enabled !== rule.enabled;

  return (
    <tr className={row}>
      <td className={`${td} num text-xs`}>{rule.name}</td>
      <td className={td}>{rule.description}</td>
      <td className={`${td} text-right`}>
        <label className="sr-only" htmlFor={`w-${rule.id}`}>
          Weight for {rule.name}
        </label>
        <Input
          id={`w-${rule.id}`}
          type="number"
          min={0}
          max={100}
          value={weight}
          onChange={(e) => setWeight(e.target.value)}
          aria-invalid={!valid}
          className="num w-16 text-right aria-[invalid=true]:border-high"
        />
      </td>
      <td className={td}>
        <label className="inline-flex cursor-pointer items-center gap-2">
          <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} className="size-4 accent-accent" />
          {enabled ? "On" : "Off"}
        </label>
      </td>
      <td className={`${td} text-right whitespace-nowrap`}>
        {update.isError && <span className="mr-2 text-xs text-high">{update.error.message}</span>}
        <Button
          variant={dirty ? "primary" : "secondary"}
          disabled={!dirty || !valid || update.isPending}
          onClick={() => update.mutate({ id: rule.id, weight: parsed, enabled })}
        >
          {update.isPending ? "Saving..." : "Save"}
        </Button>
      </td>
    </tr>
  );
}
