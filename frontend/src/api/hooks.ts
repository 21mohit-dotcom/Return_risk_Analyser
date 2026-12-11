// TanStack Query hooks: one per endpoint. Each hook caches its data under a key,
// so going back to a page shows it instantly while fresh data loads.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, send } from "./client";
import type {
  RetrainJobs,
  Activity,
  ApiHealth,
  Band,
  CaseStatus,
  CategoryReasonCell,
  CategoryStat,
  Comparison,
  CustomerDetail,
  CustomerListItem,
  Decision,
  DriftReport,
  EvaluationReport,
  GroupStat,
  Page,
  QueueCounts,
  QueueSort,
  Readiness,
  RetrainingOverview,
  ReturnDetail,
  ReviewCase,
  Rule,
  ScoreBucket,
  ScoreRequest,
  ScoreResponse,
  ScoringStats,
  Summary,
  TrendPoint,
} from "./types";

/** Narrow the queue down. Each field matches a query parameter of GET /review-queue. */
export interface QueueFilters {
  status: CaseStatus;
  category?: string;
  reason?: string;
  min_score?: number;
  max_score?: number;
  requested_from?: string;
  requested_to?: string;
  q?: string;
}

export function useReviewQueue(filters: QueueFilters, sort: QueueSort, page: number, size: number) {
  return useQuery({
    queryKey: ["review-queue", filters, sort, page, size],
    queryFn: () => get<Page<ReviewCase>>("/review-queue", { ...filters, sort, page, size }),
    placeholderData: keepPreviousData, // keep the old page on screen while the next loads
  });
}

export function useQueueCounts(filters: QueueFilters) {
  return useQuery({
    queryKey: ["review-queue", "counts", filters],
    queryFn: () => get<QueueCounts>("/review-queue/counts", { ...filters }),
    placeholderData: keepPreviousData,
  });
}

export function useReviewCase(id: number | null) {
  return useQuery({
    queryKey: ["review-case", id],
    queryFn: () => get<ReviewCase>(`/review-cases/${id}`),
    enabled: id !== null,
  });
}

export function useReturn(id: number | null | undefined) {
  return useQuery({
    queryKey: ["return", id],
    queryFn: () => get<ReturnDetail>(`/returns/${id}`),
    enabled: id != null,
  });
}

export function useDecide() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (args: { caseId: number; decision: Decision; notes?: string }) =>
      send<ReviewCase>("POST", `/review-cases/${args.caseId}/decision`, {
        decision: args.decision,
        notes: args.notes || null,
      }),
    onSuccess: (updated) => {
      client.setQueryData(["review-case", updated.id], updated);
      // The queue, the counts and the customer all change after a decision.
      void client.invalidateQueries({ queryKey: ["review-queue"] });
      void client.invalidateQueries({ queryKey: ["summary"] });
      void client.invalidateQueries({ queryKey: ["admin"] });
      void client.invalidateQueries({ queryKey: ["model", "retraining"] });
      void client.invalidateQueries({ queryKey: ["customer", updated.customer_id] });
      void client.invalidateQueries({ queryKey: ["return", updated.return_id] });
    },
  });
}

export interface CustomerFilters {
  q?: string;
  band?: Band;
  page: number;
  size: number;
}

export function useCustomers(filters: CustomerFilters) {
  return useQuery({
    queryKey: ["customers", filters],
    queryFn: () => get<Page<CustomerListItem>>("/customers", { ...filters }),
    placeholderData: keepPreviousData,
  });
}

export function useCustomer(id: number) {
  return useQuery({
    queryKey: ["customer", id],
    queryFn: () => get<CustomerDetail>(`/customers/${id}`),
  });
}

export function useSummary() {
  return useQuery({ queryKey: ["summary"], queryFn: () => get<Summary>("/analytics/summary") });
}

export function useTrends(granularity: "day" | "week" | "month", category?: string) {
  return useQuery({
    queryKey: ["trends", granularity, category],
    queryFn: () => get<TrendPoint[]>("/analytics/trends", { granularity, category }),
  });
}

export function useGroupStats(kind: "reasons" | "return-speed") {
  return useQuery({ queryKey: ["analytics", kind], queryFn: () => get<GroupStat[]>(`/analytics/${kind}`) });
}

export function useScoreDistribution() {
  return useQuery({
    queryKey: ["analytics", "score-distribution"],
    queryFn: () => get<ScoreBucket[]>("/analytics/score-distribution"),
  });
}

export function useCategoryReasons() {
  return useQuery({
    queryKey: ["analytics", "category-reasons"],
    queryFn: () => get<CategoryReasonCell[]>("/analytics/category-reasons"),
  });
}

/** Every model's opinion of a stored return. Only fetched when `enabled` (the panel is open). */
export function useReturnComparison(returnId: number | null | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ["compare", returnId],
    queryFn: () => get<Comparison>(`/returns/${returnId}/compare`),
    enabled: enabled && returnId != null,
    staleTime: Infinity, // a stored return's features never change
  });
}

export function useCompareRequest() {
  return useMutation({
    mutationFn: (body: ScoreRequest) => send<Comparison>("POST", "/score/compare", body),
  });
}

export function useReadiness() {
  return useQuery({ queryKey: ["admin", "ready"], queryFn: () => get<Readiness>("/health/ready"), retry: false });
}

export function useActivity() {
  return useQuery({ queryKey: ["admin", "activity"], queryFn: () => get<Activity>("/admin/activity") });
}

export function useScoringStats() {
  return useQuery({ queryKey: ["admin", "scoring"], queryFn: () => get<ScoringStats>("/admin/scoring") });
}

export function useCategories() {
  return useQuery({
    queryKey: ["categories"],
    queryFn: () => get<CategoryStat[]>("/analytics/categories"),
  });
}

export function useRules() {
  return useQuery({ queryKey: ["rules"], queryFn: () => get<Rule[]>("/rules") });
}

export function useUpdateRule() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (args: { id: number; weight?: number; enabled?: boolean }) =>
      send<Rule>("PUT", `/rules/${args.id}`, { weight: args.weight, enabled: args.enabled }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["rules"] }),
  });
}

export function useScore() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (args: { body: ScoreRequest; dryRun: boolean }) =>
      send<ScoreResponse>("POST", "/score/return", args.body, { dry_run: args.dryRun }),
    onSuccess: (result) => {
      if (!result.dry_run) void client.invalidateQueries();
    },
  });
}

/** The last training run's evaluation report. It only changes when the model is retrained. */
export function useModelReport() {
  return useQuery({
    queryKey: ["model", "report"],
    queryFn: () => get<EvaluationReport>("/model/report"),
    staleTime: 10 * 60_000,
    retry: false,
  });
}

/** The feedback loop: analyst labels, the live model and every retraining run. */
export function useRetraining() {
  return useQuery({
    queryKey: ["model", "retraining"],
    queryFn: () => get<RetrainingOverview>("/model/retraining"),
    staleTime: 60_000,
  });
}

/** Runs of the "Retrain live model" workflow. Checked every 15 s while one is running. */
export function useRetrainJobs() {
  const client = useQueryClient();
  return useQuery({
    queryKey: ["model", "retraining", "jobs"],
    queryFn: async () => {
      const before = client.getQueryData<RetrainJobs>(["model", "retraining", "jobs"]);
      const jobs = await get<RetrainJobs>("/model/retraining/jobs");
      // A run just finished: the results and live model may have changed.
      if (before?.running && !jobs.running) {
        void client.invalidateQueries({ queryKey: ["model", "retraining"], exact: true });
      }
      return jobs;
    },
    refetchInterval: (query) => (query.state.data?.running ? 15_000 : false),
    retry: false,
  });
}

export function useStartRetrain() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (mode: "promote" | "dry-run") => send<RetrainJobs>("POST", "/model/retraining/jobs", { mode }),
    onSuccess: (jobs) => {
      client.setQueryData(["model", "retraining", "jobs"], { ...jobs, running: true });
      // GitHub lists a new run a few seconds after it is requested.
      window.setTimeout(() => void client.invalidateQueries({ queryKey: ["model", "retraining", "jobs"] }), 5000);
    },
  });
}

/** API health for the last few minutes. Refreshed every 15 seconds while the page is open. */
export function useApiHealth(windowMinutes: number) {
  return useQuery({
    queryKey: ["monitoring", "api", windowMinutes],
    queryFn: () => get<ApiHealth>("/monitoring/api", { window_minutes: windowMinutes }),
    refetchInterval: 15_000,
    placeholderData: keepPreviousData,
  });
}

/** Drift moves over days, so the server caches it for a minute; "Check now" skips the cache. */
export function useDrift() {
  return useQuery({
    queryKey: ["monitoring", "drift"],
    queryFn: () => get<DriftReport>("/monitoring/drift"),
    staleTime: 60_000,
  });
}

export function useRefreshDrift() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => get<DriftReport>("/monitoring/drift", { refresh: true }),
    onSuccess: (report) => client.setQueryData(["monitoring", "drift"], report),
  });
}
