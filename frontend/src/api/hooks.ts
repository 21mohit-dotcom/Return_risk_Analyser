// TanStack Query hooks: one per endpoint. Each hook caches its data under a key,
// so going back to a page shows it instantly while fresh data loads.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, send } from "./client";
import type {
  Band,
  CaseStatus,
  CategoryStat,
  CustomerDetail,
  CustomerListItem,
  Decision,
  Page,
  QueueSort,
  ReturnDetail,
  ReviewCase,
  Rule,
  ScoreRequest,
  ScoreResponse,
  Summary,
  TrendPoint,
} from "./types";

export interface QueueFilters {
  status: CaseStatus;
  category?: string;
  min_score?: number;
  sort: QueueSort;
  page: number;
  size: number;
}

export function useReviewQueue(filters: QueueFilters) {
  return useQuery({
    queryKey: ["review-queue", filters],
    queryFn: () => get<Page<ReviewCase>>("/review-queue", { ...filters }),
    placeholderData: keepPreviousData, // keep the old page on screen while the next loads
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

export function useTrends(granularity: "day" | "week" | "month") {
  return useQuery({
    queryKey: ["trends", granularity],
    queryFn: () => get<TrendPoint[]>("/analytics/trends", { granularity }),
  });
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
