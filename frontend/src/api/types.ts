// TypeScript copies of the backend's Pydantic schemas (backend/app/schemas).
// If the API changes shape, TypeScript points at every screen that breaks.

export type Band = "low" | "medium" | "high";
export type Role = "analyst" | "admin";
export type Decision = "fraud" | "legit";
export type CaseStatus = "open" | "decided" | "all";
export type QueueSort = "-score" | "created" | "-refund";
export type ReturnReason =
  | "size_issue"
  | "defective"
  | "not_as_described"
  | "changed_mind"
  | "wrong_item";

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  size: number;
}

export interface Token {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  role: Role;
}

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: Role;
}

export interface ReviewCase {
  id: number;
  status: "open" | "decided";
  decision: Decision | null;
  notes: string | null;
  analyst_id: number | null;
  decided_at: string | null;
  created_at: string;
  return_id: number;
  customer_id: number;
  customer_name: string;
  score: number;
  band: Band;
  reasons: string[];
  refund_amount: number;
  category_group: string;
  reason: string;
  reason_text: string;
  requested_at: string;
}

export interface RiskScore {
  id: number;
  return_id: number;
  score: number;
  fraud_probability: number | null;
  band: Band;
  action: string;
  scorer: string;
  model_version: string;
  top_reasons: string[];
  source: string;
  scored_at: string;
}

export interface ReturnSummary {
  id: number;
  customer_id: number;
  order_id: string;
  product_id: string;
  category: string;
  category_group: string;
  requested_at: string;
  days_to_return: number;
  reason: string;
  reason_text: string;
  refund_amount: number;
  inspection_result: string | null;
  status: string;
  latest_score: number | null;
  latest_band: Band | null;
}

export interface ReturnDetail extends ReturnSummary {
  scores: RiskScore[];
  features: Record<string, unknown> | null;
  review_case_id: number | null;
  review_decision: string | null;
}

export interface CustomerListItem {
  id: number;
  name: string;
  email: string;
  city: string;
  state: string;
  signup_date: string;
  orders_count: number;
  returns_count: number;
  return_ratio: number;
  refund_total: number;
  top_return_category: string | null;
  latest_score: number | null;
  latest_band: Band | null;
  max_score: number | null;
  confirmed_fraud_cases: number;
}

export interface CustomerDetail extends CustomerListItem {
  payment_pref: string;
  last_return_at: string | null;
  flags: {
    vague_reason_returns: number;
    failed_inspections: number;
    confirmed_fraud_cases: number;
    high_risk_returns: number;
  };
  returns: ReturnSummary[];
  score_history: RiskScore[];
}

export interface Summary {
  total_returns: number;
  scored_returns: number;
  avg_return_ratio: number;
  high_risk_customers: number;
  open_review_cases: number;
  refund_at_risk: number;
  confirmed_fraud: number;
  confirmed_legit: number;
  review_precision: number | null;
  rules_fallback_share: number | null;
}

export interface TrendPoint {
  period: string;
  returns: number;
  high_risk: number;
  refund_amount: number;
}

export interface CategoryStat {
  category_group: string;
  returns: number;
  scored: number;
  high_risk: number;
  high_risk_rate: number | null;
  avg_score: number | null;
  refund_amount: number;
}

export interface Rule {
  id: number;
  name: string;
  description: string;
  weight: number;
  enabled: boolean;
}

export interface ScoreRequest {
  customer_id: number;
  order_id: string;
  item_seq?: number;
  reason: ReturnReason;
  reason_text?: string;
  refund_amount?: number | null;
  requested_at?: string | null;
}

export interface ScoreResponse {
  return_id: number | null;
  customer_id: number;
  score: number;
  fraud_probability: number | null;
  band: Band;
  action: "auto_approve" | "refund_after_inspection" | "hold_for_review";
  reasons: string[];
  scorer: "model" | "rules";
  model_version: string;
  review_case_id: number | null;
  scored_at: string;
  latency_ms: number;
  dry_run: boolean;
}

export interface QueueFacet {
  key: string;
  cases: number;
  refund_amount: number;
}

export interface QueueCounts {
  cases: number;
  refund_amount: number;
  by_category: QueueFacet[];
  by_reason: QueueFacet[];
  by_score: QueueFacet[];
}

export interface GroupStat {
  key: string;
  returns: number;
  scored: number;
  high_risk: number;
  high_risk_rate: number | null;
  avg_score: number | null;
  refund_amount: number;
}

export interface ScoreBucket {
  start: number;
  end: number;
  returns: number;
}

export interface CategoryReasonCell {
  category_group: string;
  reason: string;
  returns: number;
  scored: number;
  high_risk: number;
  high_risk_rate: number | null;
}

export interface ModelOpinion {
  model: string;
  fraud_probability: number | null;
  score: number;
  band: Band;
  would_hold: boolean;
  threshold: number | null;
  test_pr_auc: number | null;
  is_production: boolean;
}

export interface Comparison {
  return_id: number | null;
  opinions: ModelOpinion[];
  note: string | null;
}

export interface AnalystActivity {
  user_id: number;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  decided: number;
  fraud: number;
  legit: number;
  last_decided_at: string | null;
}

export interface Activity {
  analysts: AnalystActivity[];
  decisions_by_day: { day: string; fraud: number; legit: number }[];
  open_cases: number;
  oldest_open_case_at: string | null;
}

export interface ScoringStats {
  total_scores: number;
  api_scores: number;
  batch_scores: number;
  rules_scores: number;
  latency_p50_ms: number | null;
  latency_p95_ms: number | null;
  versions: { model_version: string; scorer: string; scores: number; last_scored_at: string }[];
  last_scored_at: string | null;
}

export interface Readiness {
  status: "ok" | "error";
  database: "ok" | "error";
  redis: "ok" | "error";
  scorer: "model" | "rules";
  model_version: string;
}

export interface LabelRow {
  return_id: number;
  is_fraud: boolean;
  decided_at: string;
  model_version: string;
  score: number;
}

// ---------- Model selection page: models/evaluation_report.json from training ----------

export interface PrPoint {
  recall: number;
  precision: number | null;
}

export interface TuningHistory {
  history: number[];
  fold_scores: number[];
  param_importance: Record<string, number>;
  n_trees: number | null;
}

export interface ModelResult {
  name: string;
  role: "winner" | "candidate" | "reference";
  tuning_score: number | null;
  valid_pr_auc: number | null;
  test_pr_auc: number | null;
  test_pr_auc_low: number | null;
  test_pr_auc_high: number | null;
  test_roc_auc: number | null;
  test_recall_at_80_precision: number | null;
  test_precision_top_5pct: number | null;
  threshold: number | null;
  test_precision: number;
  test_recall: number;
  test_flag_rate: number;
  test_total_cost: number;
  pr_curve: PrPoint[];
  params: Record<string, number | string | boolean | null>;
  tuning: TuningHistory | null;
}

export interface ThresholdPoint {
  threshold: number;
  total_cost: number;
  fraud_refunds_lost: number;
  review_and_friction: number;
  precision: number;
  recall: number;
  flag_rate: number;
}

export interface CalibrationBin {
  low: number;
  high: number;
  count: number;
  mean_predicted: number;
  actual_rate: number;
}

export interface PatternGroup {
  label: string;
  count: number;
  push: number;
}

export interface FeaturePattern {
  feature: string;
  kind: "number" | "category" | "values";
  mean_abs_shap: number;
  groups: PatternGroup[];
}

export interface ExperimentRun {
  label: string;
  weight?: number;
  valid_pr_auc: number | null;
  valid_ece: number | null;
  valid_mean_predicted: number | null;
  valid_actual_rate: number | null;
  test_pr_auc?: number | null;
  test_ece?: number | null;
}

export interface EvaluationReport {
  version: number;
  generated_at: string;
  winner: string;
  seed: number;
  n_trials: number;
  cost_model: { review_cost: number; honest_friction_cost: number };
  split: {
    valid_start: string;
    test_start: string;
    tuning_fold_start: string;
    dropped_unlabelled: number;
    sizes: { name: string; returns: number; fraud_rate: number | null }[];
  };
  models: ModelResult[];
  costs: ({ policy: string } & Record<string, number | null>)[];
  threshold: { chosen: number; valid: ThresholdPoint[]; test: ThresholdPoint[] };
  confusion: { tp: number; fp: number; fn: number; tn: number };
  calibration: {
    before: CalibrationBin[];
    after: CalibrationBin[];
    summary: { name: string; brier: number | null; ece: number | null; mean_predicted: number | null; actual_rate: number | null }[];
  };
  score_histogram: { low: number; high: number; fraud: number; honest: number }[];
  importance: { feature: string; mean_abs_shap: number }[];
  patterns: FeaturePattern[];
  pattern_recall: { pattern: string; fraud_returns: number; rules_high_band: number | null; model: number | null }[];
  logistic_weights: { feature: string; weight: number; odds_ratio: number }[];
  experiments: {
    params: Record<string, number | string>;
    class_weight: { fraud_share_train: number | null; runs: ExperimentRun[] };
    drift: {
      runs: ExperimentRun[];
      medians: { feature: string; drifting: boolean; train_median: number | null; valid_median: number | null; test_median: number | null }[];
    };
  };
  examples: {
    return_id: string;
    refund_amount: number;
    fraud_probability: number;
    is_fraud: boolean;
    fraud_pattern: string | null;
    reasons: string[];
  }[];
}

// ---------- Retraining (GET /model/retraining) ----------

export interface HoldoutMetrics {
  pr_auc: number | null;
  roc_auc: number | null;
  recall_at_80_precision: number | null;
  precision: number;
  recall: number;
  hold_rate: number;
  total_cost: number;
  fraud_refunds_lost: number;
  threshold: number;
  // Recorded since the results page was added; older runs leave them out.
  fraud_caught?: number | null;
  fraud_missed?: number | null;
  false_alarms?: number | null;
  held?: number | null;
  fraud_refunds_saved?: number | null;
  review_cost?: number | null;
  friction_cost?: number | null;
}

export interface RunModel {
  version: string;
  family: string;
  trained_at: string | null;
  metrics: HoldoutMetrics;
}

export interface SplitRows {
  rows: number;
  fraud: number;
  analyst: number;
}

export interface RetrainRun {
  id: number;
  started_at: string;
  finished_at: string;
  outcome: "promoted" | "kept" | "dry_run";
  checks: { name: "pr_auc" | "cost"; passed: boolean; detail: string }[];
  champion: RunModel;
  challenger: RunModel;
  holdout_from: string;
  data_end: string;
  rows: Record<"train" | "calibration" | "holdout", SplitRows>;
  analyst_labels: number;
  new_analyst_labels: number;
  label_conflicts: number;
  labels_through: string | null;
}

export interface RetrainingOverview {
  live: {
    version: string;
    family: string | null;
    threshold: number | null;
    trained_at: string | null;
    source: "training" | "retraining" | "rules";
  };
  labels: {
    total: number;
    fraud: number;
    legit: number;
    since_last_run: number;
    disagree_with_inspection: number;
    by_week: { week: string; fraud: number; legit: number }[];
  };
  policy: {
    holdout_share: number;
    calibration_share: number;
    min_new_labels: number;
    max_pr_auc_drop: number;
  };
  runs: RetrainRun[];
}

// ---------- Monitoring (GET /monitoring/api and /monitoring/drift) ----------

export type HealthStatus = "healthy" | "warning" | "problem" | "idle";
export type DriftStatus = "stable" | "watch" | "drift" | "not_enough_data";
export type PsiStatus = "stable" | "watch" | "drift";

export interface MinutePoint {
  minute: string;
  requests: number;
  errors: number;
  p95_ms: number | null;
}

export interface EndpointStat {
  method: string;
  route: string;
  requests: number;
  errors: number;
  rate_limited: number;
  p95_ms: number;
}

export interface ApiHealth {
  status: HealthStatus;
  findings: string[];
  window_minutes: number;
  process_started_at: string;
  requests: number;
  errors: number;
  client_errors: number;
  rate_limited: number;
  error_rate: number;
  p50_ms: number | null;
  p95_ms: number | null;
  p99_ms: number | null;
  per_minute: MinutePoint[];
  endpoints: EndpointStat[];
  scoring: {
    saved_scores: number;
    rules_fallback: number;
    p50_ms: number | null;
    p95_ms: number | null;
    high_share: number | null;
  };
  model_version: string;
  scorer: "model" | "rules";
}

export interface DriftPeriod {
  start: string;
  end: string;
  returns: number;
  avg_score: number | null;
  high_share: number | null;
  model_versions: string[];
}

export interface FeatureDrift {
  name: string;
  label: string;
  psi: number;
  status: PsiStatus;
  reference: string;
  current: string;
}

export interface DriftReport {
  status: DriftStatus;
  summary: string;
  checked_at: string;
  reference: DriftPeriod | null;
  current: DriftPeriod | null;
  score_psi: number | null;
  score_status: PsiStatus | null;
  score_bins: { label: string; reference_share: number; current_share: number }[];
  features: FeatureDrift[];
  notes: string[];
  thresholds: { watch: number; drift: number };
}

/** One run of the "Retrain live model" GitHub Actions workflow. */
export interface RetrainJob {
  id: number;
  status: string; // queued | in_progress | completed
  conclusion: string | null; // success | failure | cancelled ... once completed
  started_at: string;
  url: string;
  started_by: string | null;
}

export interface RetrainJobs {
  enabled: boolean; // false when the server has no GitHub token (local setup)
  workflow_url: string | null;
  running: boolean;
  jobs: RetrainJob[];
}
