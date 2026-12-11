import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { RetrainingPage } from "./RetrainingPage";

const overview = (newReviews: number) => ({
  live: { version: "catboost-1", family: "catboost", threshold: 0.2, trained_at: null, source: "training" },
  labels: { total: newReviews, fraud: newReviews, legit: 0, since_last_run: newReviews, disagree_with_inspection: 0, by_week: [] },
  policy: { holdout_share: 0.5, calibration_share: 0.2, min_new_labels: 20, max_pr_auc_drop: 0.005 },
  runs: [],
});

const finishedJob = {
  id: 7,
  status: "completed",
  conclusion: "success",
  started_at: "2026-12-11T11:15:00Z",
  url: "https://github.com/o/r/actions/runs/7",
  started_by: "mohit",
};

function stubApi(role: "admin" | "analyst", opts: { enabled?: boolean; newReviews?: number } = {}) {
  const calls: { method: string; url: string }[] = [];
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ method, url });
      if (url.endsWith("/auth/me")) return json({ id: 1, email: `${role}@x.dev`, full_name: role, role });
      if (url.endsWith("/model/retraining")) return json(overview(opts.newReviews ?? 25));
      if (url.endsWith("/model/retraining/jobs")) {
        const enabled = opts.enabled ?? true;
        if (method === "POST") return json({ enabled, workflow_url: null, running: true, jobs: [] }, 202);
        return json({ enabled, workflow_url: null, running: false, jobs: enabled ? [finishedJob] : [] });
      }
      return json({ detail: "not found" }, 404);
    }),
  );
  return calls;
}

function renderPage() {
  setToken("token");
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthProvider>
        <MemoryRouter>
          <RetrainingPage />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("Retraining runs panel", () => {
  it("lets an admin start a run", async () => {
    const calls = stubApi("admin");
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Run retraining" }));
    expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/model/retraining/jobs"))).toBe(true);
    expect(await screen.findByRole("button", { name: "Run in progress" })).toBeDisabled();
  });

  it("shows analysts the runs but no button", async () => {
    stubApi("analyst");
    renderPage();
    expect(await screen.findByText("Finished")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Run retraining" })).not.toBeInTheDocument();
  });

  it("waits for enough reviews", async () => {
    stubApi("admin", { newReviews: 5 });
    renderPage();
    expect(await screen.findByRole("button", { name: "Run retraining" })).toBeDisabled();
  });

  it("stays hidden when the server has no GitHub token", async () => {
    stubApi("admin", { enabled: false });
    renderPage();
    expect(await screen.findByText("No retraining runs yet")).toBeInTheDocument();
    expect(screen.queryByText("Retraining runs")).not.toBeInTheDocument();
  });
});
