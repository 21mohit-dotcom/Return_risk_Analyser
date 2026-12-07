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
