// "How the model was chosen": the training run's evidence, laid out as the story an
// interviewer asks for. Every number and sentence comes from
// models/evaluation_report.json, written by the last training run.
import { useState } from "react";
import { useModelReport } from "../api/hooks";
import type { EvaluationReport, ModelResult } from "../api/types";
import { ApiError } from "../api/client";
import {
  DivergingBars,
  HBar,
  IntervalBar,
  PatternCard,
  PrCurves,
  PrecisionRecallByThreshold,
  ReliabilityChart,
  SeparationChart,
  ThresholdCostChart,
  TuningChart,
  UP,
  DOWN,
} from "../components/ModelCharts";
import { EmptyState, ErrorState } from "../components/states";
import { row, td, tdNum, th, thNum } from "../components/table";
import { PageHeader, Panel } from "../components/ui";
import { cx } from "../lib/cx";
import { formatDateTime, humanize } from "../lib/format";
import {
  calibrationNotes,
  candidatesOf,
  classWeightNotes,
  driftNotes,
  f3,
  leadSentence,
  pct,
  rankingNotes,
  thresholdNotes,
  tuningNotes,
  winnerOf,
} from "../lib/modelNotes";

const SECTIONS = [
  ["setup", "1. How the data was split"],
  ["ranking", "2. Which model ranks fraud best"],
  ["tuning", "3. How each model was tuned"],
  ["weights", "4. Class weights and imbalance"],
  ["drift", "5. The leakage and drift fix"],
  ["threshold", "6. Where to draw the line"],
  ["calibration", "7. Can the probabilities be trusted"],
  ["learned", "8. What the model learned"],
  ["interview", "9. Interview answers"],
] as const;

export function ModelPage() {
  const report = useModelReport();
  return (
    <>
      <PageHeader title="How the model was chosen" />
      {report.isPending ? (
        <div className="space-y-4" aria-busy="true">
          <div className="skeleton h-5 w-2/3" />
          <div className="skeleton h-[320px] w-full" />
          <div className="skeleton h-[240px] w-full" />
        </div>
      ) : report.isError ? (
        <Panel>
          {report.error instanceof ApiError && report.error.status === 404 ? (
            <EmptyState title="Training has not written a report yet">
              This page reads <code className="font-mono">models/evaluation_report.json</code>, which training writes. In
              PowerShell run <code className="font-mono">docker compose --profile setup run --rm setup</code> (it retrains
              once, 5 to 10 minutes), then reload.
            </EmptyState>
          ) : (
            <ErrorState error={report.error} onRetry={() => void report.refetch()} />
          )}
        </Panel>
      ) : (
        <Report r={report.data} />
      )}
    </>
  );
}

function Report({ r }: { r: EvaluationReport }) {
  const w = winnerOf(r);
  return (
    <div className="grid gap-10 lg:grid-cols-[13rem_minmax(0,1fr)]">
      <nav aria-label="On this page" className="hidden lg:block">
        <ol className="sticky top-6 space-y-1 border-l border-line text-[13px]">
          {SECTIONS.map(([id, label]) => (
            <li key={id}>
              <a href={`#${id}`} className="-ml-px block border-l border-transparent py-0.5 pl-3 text-muted transition-colors duration-150 hover:border-ink hover:text-ink">
                {label}
              </a>
            </li>
          ))}
        </ol>
      </nav>

      <div className="min-w-0 space-y-12">
        <header>
          <p className="max-w-3xl text-[15px] leading-relaxed text-ink">{leadSentence(r)}</p>
          <dl className="mt-5 grid grid-cols-2 gap-x-8 gap-y-3 border-y border-line py-4 sm:grid-cols-4">
            <Fig label="In production" value={w.name} sans />
            <Fig label="Test PR-AUC (95% interval)" value={`${f3(w.test_pr_auc)}`} sub={`${f3(w.test_pr_auc_low)} to ${f3(w.test_pr_auc_high)}`} />
            <Fig label="Fraud caught at its threshold" value={pct(w.test_recall)} sub={`${pct(w.test_precision)} of holds are fraud`} />
            <Fig label="Trained" value={formatDateTime(r.generated_at)} sub={`seed ${r.seed}, ${r.n_trials} Optuna trials per model`} />
          </dl>
        </header>

        <SetupSection r={r} />
        <RankingSection r={r} />
        <TuningSection r={r} />
        <WeightsSection r={r} />
        <DriftSection r={r} />
        <ThresholdSection r={r} />
        <CalibrationSection r={r} />
        <LearnedSection r={r} />
        <InterviewSection r={r} />
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------------------

function Section({ id, title, lead, children }: { id: string; title: string; lead: string; children: React.ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-6">
      <h2 id={`${id}-h`} className="text-lg font-semibold tracking-[-0.01em]">
        {title}
      </h2>
      <p className="mt-1 mb-4 max-w-3xl text-[13px] text-muted">{lead}</p>
      {children}
    </section>
  );
}

function Notes({ items }: { items: string[] }) {
  if (!items.length) return null;
  return (
    <div className="mt-4 max-w-3xl border-l-2 border-accent pl-4">
      <h3 className="mb-1.5 text-xs font-semibold tracking-wide text-muted uppercase">What we observed</h3>
      <ul className="space-y-1.5 text-[13px] leading-relaxed text-ink-2">
        {items.map((t) => (
          <li key={t}>{t}</li>
        ))}
      </ul>
    </div>
  );
}

function Fig({ label, value, sub, sans }: { label: string; value: string; sub?: string; sans?: boolean }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={cx("mt-1 text-lg leading-tight", sans ? "font-semibold" : "num")}>{value}</dd>
      {sub && <dd className="num mt-0.5 text-[11px] text-muted">{sub}</dd>}
    </div>
  );
}

function ChartPanel({ title, sub, children, className }: { title: string; sub?: string; children: React.ReactNode; className?: string }) {
  return (
    <Panel className={cx("p-5", className)}>
      <h3 className="font-medium">{title}</h3>
      {sub && <p className="mt-0.5 mb-3 text-xs text-muted">{sub}</p>}
      {!sub && <div className="mb-3" />}
      {children}
    </Panel>
  );
}

// --------------------------------------------------------------------------------------

function SetupSection({ r }: { r: EvaluationReport }) {
  const total = r.split.sizes.reduce((a, s) => a + s.returns, 0) || 1;
  const tone = { Train: "bg-line-strong", Valid: "bg-accent/60", Test: "bg-accent" } as Record<string, string>;
  const role = {
    Train: `before ${r.split.valid_start}: models learn here`,
    Valid: `${r.split.valid_start} to ${r.split.test_start}: calibration and threshold`,
    Test: `from ${r.split.test_start}: scored once, at the end`,
  } as Record<string, string>;
  return (
    <Section
      id="setup"
      title="1. How the data was split"
      lead="By time, never at random. A fraud model is used on next month's returns, so it is tested on later months than it learned from. A random split would let it peek at the future."
    >
      <Panel className="p-5">
        <div className="flex h-9 overflow-hidden rounded-ui" role="img" aria-label="Train, validation and test months as shares of returns">
          {r.split.sizes.map((s) => (
            <div key={s.name} className={cx("flex items-center px-3 text-xs font-medium", tone[s.name], s.name === "Train" ? "text-ink" : "text-white")} style={{ width: `${(s.returns / total) * 100}%` }}>
              {s.name}
            </div>
          ))}
        </div>
        <table className="mt-4 w-full text-[13px]">
          <thead>
            <tr className="border-b border-line">
              <th className={th}>Part</th>
              <th className={th}>Months and job</th>
              <th className={thNum}>Returns</th>
              <th className={thNum}>Fraud rate</th>
            </tr>
          </thead>
          <tbody>
            {r.split.sizes.map((s) => (
              <tr key={s.name} className={row}>
                <td className={cx(td, "font-medium")}>{s.name}</td>
                <td className={cx(td, "text-ink-2")}>{role[s.name]}</td>
                <td className={tdNum}>{s.returns.toLocaleString("en-US")}</td>
                <td className={tdNum}>{pct(s.fraud_rate, 1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
      <Notes
        items={[
          `${r.split.dropped_unlabelled.toLocaleString("en-US")} returns were left out of train and valid because their inspection (the label) finished after the cut date. Using them would leak information from the future.`,
          `Tuning used two expanding time folds inside the training months (from ${r.split.tuning_fold_start}), so the hyperparameter search never touched the validation or test months.`,
          "Every feature is computed only from what was known when the return was requested (the customer's earlier orders and returns), the same code the live API uses.",
        ]}
      />
    </Section>
  );
}

function RankingSection({ r }: { r: EvaluationReport }) {
  const w = winnerOf(r);
  return (
    <Section
      id="ranking"
      title="2. Which model ranks fraud best"
      lead="PR-AUC (area under the precision-recall curve) is the main score: with only about 1 return in 9 being fraud, accuracy would reward a model that approves everything. Four candidates raced with the same features, folds and tuning budget; rules and logistic regression are reference points."
    >
      <Panel className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line">
              <th className={th}>Model</th>
              <th className={thNum} title="Mean PR-AUC on the two tuning folds: what the winner was chosen by">
                Tuning score
              </th>
              <th className={thNum}>Test PR-AUC</th>
              <th className={th}>95% interval (0.2 to 0.9)</th>
              <th className={thNum}>ROC-AUC</th>
              <th className={thNum} title="Share of fraud caught while 80% of holds are fraud">
                Recall at 80% precision
              </th>
              <th className={thNum}>Threshold</th>
              <th className={thNum}>Test cost</th>
            </tr>
          </thead>
          <tbody>
            {r.models.map((m) => (
              <tr key={m.name} className={cx(row, m.role === "winner" && "bg-accent-soft/60")}>
                <td className={cx(td, "whitespace-nowrap")}>
                  <span className={cx(m.role === "winner" && "font-semibold")}>{m.name}</span>
                  {m.role === "winner" && <span className="ml-2 text-[11px] font-medium text-accent">chosen</span>}
                  {m.role === "reference" && <span className="ml-2 text-[11px] text-muted">reference</span>}
                </td>
                <td className={tdNum}>{f3(m.tuning_score)}</td>
                <td className={cx(tdNum, m.role === "winner" && "font-semibold")}>{f3(m.test_pr_auc)}</td>
                <td className={cx(td, "w-[22%]")}>
                  <IntervalBar m={m} />
                </td>
                <td className={tdNum}>{f3(m.test_roc_auc)}</td>
                <td className={tdNum}>{pct(m.test_recall_at_80_precision)}</td>
                <td className={tdNum}>{m.threshold == null ? "n/a" : m.threshold.toFixed(2)}</td>
                <td className={tdNum}>R${Math.round(m.test_total_cost).toLocaleString("en-US")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
      <div className="mt-6">
        <ChartPanel title="How much precision does each model keep as it catches more fraud?" sub="Precision-recall curves on the test months. Click a model to bring it to the front.">
          <PrCurves models={r.models} initial={w.name} />
        </ChartPanel>
      </div>
      <Notes items={rankingNotes(r)} />
    </Section>
  );
}

function TuningSection({ r }: { r: EvaluationReport }) {
  const cands = candidatesOf(r).filter((m) => m.tuning);
  const [name, setName] = useState(winnerOf(r).name);
  const m = cands.find((c) => c.name === name) ?? cands[0];
  if (!m) return null;
  const imp = Object.entries(m.tuning?.param_importance ?? {}).sort((a, b) => b[1] - a[1]);
  return (
    <Section
      id="tuning"
      title="3. How each model was tuned"
      lead={`Optuna's TPE sampler tried ${r.n_trials} settings per model. Each trial trains on the tuning folds and is scored by mean PR-AUC; TPE then proposes settings near the good ones. Boosters stop adding trees when validation log-loss stops improving (early stopping).`}
    >
      <div role="tablist" aria-label="Candidate" className="mb-4 flex gap-1 border-b border-line">
        {cands.map((c) => (
          <button
            key={c.name}
            role="tab"
            type="button"
            aria-selected={c.name === m.name}
            onClick={() => setName(c.name)}
            className={cx(
              "-mb-px border-b-2 px-3 py-2 text-[13px] transition-colors duration-150",
              c.name === m.name ? "border-accent font-medium text-ink" : "border-transparent text-muted hover:text-ink",
            )}
          >
            {c.name}
            {c.role === "winner" && <span className="ml-1.5 text-[11px] text-accent">chosen</span>}
          </button>
        ))}
      </div>
      <div className="grid gap-6 xl:grid-cols-[3fr_2fr]">
        <ChartPanel title={`Did ${m.name}'s search keep finding better settings?`} sub="Grey dots: each trial's mean PR-AUC on the tuning folds. Teal: best so far.">
          <TuningChart model={m} />
        </ChartPanel>
        <ChartPanel title="Which settings mattered?" sub="Share of the score's variation explained by each setting (Optuna fANOVA importance).">
          {imp.length ? (
            imp.map(([k, v]) => <HBar key={k} label={k} value={v} max={imp[0]?.[1] ?? 1} text={pct(v)} />)
          ) : (
            <p className="text-[13px] text-muted">Needs more trials to estimate.</p>
          )}
        </ChartPanel>
      </div>
      <Panel className="mt-6 p-5">
        <h3 className="mb-3 font-medium">Chosen settings for {m.name}</h3>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-3 xl:grid-cols-4">
          {Object.entries(m.params)
            .sort(([a], [b]) => a.localeCompare(b))
            .map(([k, v]) => (
              <div key={k}>
                <dt className="font-mono text-[11px] text-muted">{k}</dt>
                <dd className="num text-[13px]">{typeof v === "number" ? (Number.isInteger(v) ? v : v.toPrecision(3)) : String(v)}</dd>
              </div>
            ))}
        </dl>
      </Panel>
      <Notes items={tuningNotes(m, r.n_trials)} />
    </Section>
  );
}

function ExperimentTable({ runs, cols }: { runs: EvaluationReport["experiments"]["class_weight"]["runs"]; cols: [string, keyof (typeof runs)[number], "num" | "pct"][] }) {
  return (
    <Panel className="overflow-x-auto">
      <table className="w-full text-[13px]">
        <thead>
          <tr className="border-b border-line">
            <th className={th}>Run</th>
            {cols.map(([label]) => (
              <th key={label} className={thNum}>
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {runs.map((run, i) => (
            <tr key={run.label} className={cx(row, i === 0 && "bg-accent-soft/60")}>
              <td className={td}>
                {run.label}
                {i === 0 && <span className="ml-2 text-[11px] font-medium text-accent">used</span>}
              </td>
              {cols.map(([label, key, kind]) => {
                const v = run[key] as number | null | undefined;
                return (
                  <td key={label} className={tdNum}>
                    {kind === "pct" ? pct(v, 1) : f3(v)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

function ExperimentFootnote({ r }: { r: EvaluationReport }) {
  const p = r.experiments.params;
  return (
    <p className="mt-2 text-xs text-muted">
      Controlled experiment: one fixed LightGBM ({Object.entries(p)
        .filter(([k]) => k !== "objective")
        .map(([k, v]) => `${k}=${String(v)}`)
        .join(", ")}
      ) trained on the training months, changing only one thing per run. Re-run on every training.
    </p>
  );
}

function WeightsSection({ r }: { r: EvaluationReport }) {
  return (
    <Section
      id="weights"
      title="4. Class weights and imbalance"
      lead="A common reflex with rare fraud is to weight it up (scale_pos_weight or class_weight='balanced'). We measured what that does instead of assuming."
    >
      <ExperimentTable
        runs={r.experiments.class_weight.runs}
        cols={[
          ["Valid PR-AUC", "valid_pr_auc", "num"],
          ["Calibration error", "valid_ece", "num"],
          ["Mean predicted", "valid_mean_predicted", "pct"],
          ["Actual fraud rate", "valid_actual_rate", "pct"],
        ]}
      />
      <ExperimentFootnote r={r} />
      <Notes items={classWeightNotes(r)} />
    </Section>
  );
}

function DriftSection({ r }: { r: EvaluationReport }) {
  return (
    <Section
      id="drift"
      title="5. The leakage and drift fix"
      lead="Two natural features, account age and number of earlier orders, looked useful but quietly broke the tree models on later months. The same controlled experiment shows why."
    >
      <div className="grid gap-6 xl:grid-cols-2">
        <ExperimentTable
          runs={r.experiments.drift.runs}
          cols={[
            ["Valid PR-AUC", "valid_pr_auc", "num"],
            ["Test PR-AUC", "test_pr_auc", "num"],
          ]}
        />
        <Panel className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="border-b border-line">
                <th className={th}>Feature (median)</th>
                <th className={thNum}>Train</th>
                <th className={thNum}>Valid</th>
                <th className={thNum}>Test</th>
              </tr>
            </thead>
            <tbody>
              {r.experiments.drift.medians.map((m) => (
                <tr key={m.feature} className={row}>
                  <td className={cx(td, "font-mono text-xs")}>
                    {m.feature}
                    <span className={cx("ml-2 font-sans text-[11px]", m.drifting ? "text-high" : "text-muted")}>{m.drifting ? "drifts, dropped" : "stable, used"}</span>
                  </td>
                  <td className={tdNum}>{m.train_median?.toFixed(1) ?? "n/a"}</td>
                  <td className={tdNum}>{m.valid_median?.toFixed(1) ?? "n/a"}</td>
                  <td className={tdNum}>{m.test_median?.toFixed(1) ?? "n/a"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>
      <ExperimentFootnote r={r} />
      <Notes items={driftNotes(r)} />
    </Section>
  );
}

function ThresholdSection({ r }: { r: EvaluationReport }) {
  const c = r.confusion;
  const maxCost = Math.max(...r.costs.map((x) => x.total_cost ?? 0), 1);
  return (
    <Section
      id="threshold"
      title="6. Where to draw the line"
      lead="A model gives a probability; the business needs hold or approve. Each outcome has a price: a missed fraud loses its refund, every hold costs analyst time, and holding an honest customer costs goodwill. The threshold is the one with the lowest total cost on the validation months."
    >
      <div className="grid gap-6 xl:grid-cols-[3fr_2fr]">
        <ChartPanel title="Which threshold loses the least money?" sub={`${r.winner}'s total cost at every threshold. Chosen on the validation months, then checked on test.`}>
          <ThresholdCostChart report={r} />
        </ChartPanel>
        <ChartPanel title={`What happens on the test months at ${r.threshold.chosen.toFixed(2)}?`} sub="Confusion matrix: each test return by what the model did and what it really was.">
          <table className="w-full text-[13px]" aria-label="Confusion matrix">
            <thead>
              <tr>
                <th className="w-1/3" />
                <th className={thNum}>Really fraud</th>
                <th className={thNum}>Really honest</th>
              </tr>
            </thead>
            <tbody>
              <tr className="border-t border-line">
                <th className={cx(th, "py-4")}>Held</th>
                <td className="num px-3 text-right text-lg font-medium text-accent" title="True positives: fraud caught">
                  {c.tp.toLocaleString("en-US")}
                  <div className="text-[11px] font-normal text-muted">caught</div>
                </td>
                <td className="num px-3 text-right text-lg" title="False positives: honest customers held">
                  {c.fp.toLocaleString("en-US")}
                  <div className="text-[11px] text-muted">honest held</div>
                </td>
              </tr>
              <tr className="border-t border-line">
                <th className={cx(th, "py-4")}>Approved</th>
                <td className="num px-3 text-right text-lg text-high" title="False negatives: fraud refunded">
                  {c.fn.toLocaleString("en-US")}
                  <div className="text-[11px] text-muted">missed</div>
                </td>
                <td className="num px-3 text-right text-lg" title="True negatives">
                  {c.tn.toLocaleString("en-US")}
                  <div className="text-[11px] text-muted">approved</div>
                </td>
              </tr>
            </tbody>
          </table>
        </ChartPanel>
      </div>
      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <ChartPanel title="What does a stricter threshold trade away?" sub="Test months. Moving right holds fewer returns: precision rises, recall falls.">
          <PrecisionRecallByThreshold report={r} />
        </ChartPanel>
        <ChartPanel title="How much does each policy cost on the test months?" sub="Missed fraud refunds plus review and goodwill cost, in R$. Lower is better.">
          {r.costs.map((x) => (
            <HBar
              key={x.policy}
              label={x.policy}
              value={x.total_cost ?? 0}
              max={maxCost}
              mono={false}
              labelWidth="minmax(0,17rem)"
              colour={x.policy.startsWith(r.winner) ? "bg-accent" : "bg-line-strong"}
              text={`R$${Math.round((x.total_cost ?? 0) / 100) / 10}k`}
            />
          ))}
        </ChartPanel>
      </div>
      <Notes items={thresholdNotes(r)} />
    </Section>
  );
}

function CalibrationSection({ r }: { r: EvaluationReport }) {
  return (
    <Section
      id="calibration"
      title="7. Can the probabilities be trusted?"
      lead="Tree models rank well but their raw scores are not real probabilities. Platt scaling (a small logistic regression on the validation months) maps scores to probabilities, so 0.3 means about 3 in 10 are fraud."
    >
      <div className="grid gap-6 xl:grid-cols-2">
        <ChartPanel title="When the model says 30%, is it fraud 30% of the time?" sub="Test months, 10 probability bins (bins with fewer than 15 returns hidden). The dashed diagonal is perfect calibration.">
          <ReliabilityChart before={r.calibration.before} after={r.calibration.after} />
        </ChartPanel>
        <ChartPanel title="Does the model separate fraud from honest returns?" sub="Share of each group by predicted probability, test months. Shares, not counts, so both shapes are visible.">
          <SeparationChart report={r} />
        </ChartPanel>
      </div>
      <Notes items={calibrationNotes(r)} />
    </Section>
  );
}

function LearnedSection({ r }: { r: EvaluationReport }) {
  const maxImp = r.importance[0]?.mean_abs_shap ?? 1;
  const maxW = Math.max(...r.logistic_weights.map((x) => Math.abs(x.weight)), 0.01);
  return (
    <Section
      id="learned"
      title="8. What the model learned"
      lead="SHAP values split each prediction into one push per feature (in log-odds), so they add up to the score exactly. Averaged over 1,000 test returns they show what drives the model and in which direction."
    >
      <div className="grid gap-6 xl:grid-cols-2">
        <ChartPanel title={`Which features move ${r.winner}'s score most?`} sub="Mean absolute SHAP value, test months.">
          {r.importance.slice(0, 12).map((x) => (
            <HBar key={x.feature} label={x.feature} value={x.mean_abs_shap} max={maxImp} text={x.mean_abs_shap.toFixed(3)} />
          ))}
        </ChartPanel>
        <ChartPanel title="What weights did logistic regression learn?" sub="Coefficients on standardised inputs: one standard deviation more multiplies the fraud odds by e^weight. Correlated features share weight, so read each sign together with its neighbours.">
          <DivergingBars
            rows={r.logistic_weights.map((x) => ({
              label: x.feature,
              value: x.weight,
              hint: `odds x${x.odds_ratio.toFixed(2)} per standard deviation`,
            }))}
            max={maxW}
            labelWidth="minmax(0,14rem)"
            format={(v) => `${v >= 0 ? "+" : ""}${v.toFixed(2)}`}
          />
          <Legend2 />
        </ChartPanel>
      </div>
      <h3 className="mt-8 mb-1 font-medium">Patterns behind the top features</h3>
      <p className="mb-4 text-xs text-muted">Average SHAP push for each range of values. This is where the fraud patterns show up.</p>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {r.patterns.map((p) => (
          <PatternCard key={p.feature} pattern={p} />
        ))}
      </div>
      <Legend2 />
      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Panel className="overflow-x-auto">
          <h3 className="px-5 pt-5 pb-2 font-medium">Which fraud patterns does it catch?</h3>
          <table className="w-full text-[13px]">
            <thead>
              <tr className="border-b border-line">
                <th className={th}>Simulated pattern</th>
                <th className={thNum}>Fraud returns</th>
                <th className={thNum}>Rules (High band)</th>
                <th className={thNum}>{r.winner}</th>
              </tr>
            </thead>
            <tbody>
              {r.pattern_recall.map((p) => (
                <tr key={p.pattern} className={row}>
                  <td className={td}>{humanize(p.pattern)}</td>
                  <td className={tdNum}>{p.fraud_returns}</td>
                  <td className={tdNum}>{pct(p.rules_high_band)}</td>
                  <td className={cx(tdNum, "font-medium")}>{pct(p.model)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
        <Panel className="p-5">
          <h3 className="mb-3 font-medium">The three riskiest test returns, explained</h3>
          <ul className="space-y-3 text-[13px]">
            {r.examples.map((e) => (
              <li key={e.return_id}>
                <span className="font-mono text-xs">{e.return_id}</span>{" "}
                <span className="num">p = {e.fraud_probability.toFixed(2)}</span>,{" "}
                <span className="text-muted">{e.is_fraud ? `really fraud (${humanize(e.fraud_pattern)})` : "really honest"}</span>
                <div className="mt-0.5 text-ink-2">{e.reasons.join("; ")}</div>
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </Section>
  );
}

function Legend2() {
  return (
    <div className="mt-3 flex gap-4 text-xs text-ink-2">
      <span className="flex items-center gap-1.5">
        <span className="size-2.5 rounded-[2px]" style={{ background: UP }} /> pushes toward fraud
      </span>
      <span className="flex items-center gap-1.5">
        <span className="size-2.5 rounded-[2px]" style={{ background: DOWN }} /> pushes toward honest
      </span>
    </div>
  );
}

function InterviewSection({ r }: { r: EvaluationReport }) {
  const w = winnerOf(r);
  const qa: [string, string][] = [
    [
      "How did you choose the model?",
      `Four model families raced with the same features, time folds and ${r.n_trials}-trial Optuna budget. I picked the best mean PR-AUC on the tuning folds (${w.name}, ${f3(w.tuning_score)}) and only then scored the test months once (${f3(w.test_pr_auc)}).`,
    ],
    [
      "Why PR-AUC and not accuracy or ROC-AUC?",
      `Fraud is about ${pct(r.split.sizes[2]?.fraud_rate)} of returns. Approving everything is ${pct(1 - (r.split.sizes[2]?.fraud_rate ?? 0))} accurate and useless. ROC-AUC is inflated by the many easy honest returns (${f3(w.test_roc_auc)} here); PR-AUC focuses on the fraud we hold.`,
    ],
    [
      "How did you choose hyperparameters?",
      "Optuna TPE search, objective = mean PR-AUC over two expanding time folds, early stopping on log-loss for boosters, then refit on all training months with the found number of trees. Section 3 shows each search and which settings mattered.",
    ],
    ["How did you handle class imbalance? Did you use class weights?", classWeightNotes(r).join(" ")],
    ["How did you pick the threshold?", thresholdNotes(r).slice(0, 2).join(" ")],
    ["How do you know it is not overfit?", rankingNotes(r).find((n) => n.startsWith("Tuning score")) ?? "Time-based test months that played no part in any choice."],
    ["Any leakage or drift problems?", driftNotes(r).join(" ")],
    [
      "Is the difference between the top models real?",
      `Bootstrap intervals (300 resamples of the test months) overlap for ${candidatesOf(r)
        .filter((m: ModelResult) => m.name !== w.name)
        .map((m) => m.name)
        .join(", ")}, so the boosters are close to tied. I would rather say that than oversell a 0.01 gap.`,
    ],
    [
      "What would you do next?",
      "Retrain on analyst decisions (each fraud or legit click is a label), watch feature drift and calibration monthly, and run the next model as a shadow challenger against production before switching.",
    ],
  ];
  return (
    <Section id="interview" title="9. Interview answers" lead="Short answers built from this run's numbers. Say them in your own words.">
      <Panel className="divide-y divide-line">
        {qa.map(([q, a]) => (
          <details key={q} className="group px-5 py-3">
            <summary className="cursor-pointer list-none text-[13px] font-medium marker:hidden">
              <span className="mr-2 inline-block text-muted transition-transform duration-150 group-open:rotate-90">›</span>
              {q}
            </summary>
            <p className="mt-2 max-w-3xl pl-5 text-[13px] leading-relaxed text-ink-2">{a}</p>
          </details>
        ))}
      </Panel>
    </Section>
  );
}
