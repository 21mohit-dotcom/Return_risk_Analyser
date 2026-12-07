import { Download, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { download } from "../api/client";
import { useCustomers } from "../api/hooks";
import type { Band } from "../api/types";
import { Pagination } from "../components/Pagination";
import { EmptyState, ErrorState, FullRow, SkeletonRows } from "../components/states";
import { clickableRow, td, tdNum, th, thNum } from "../components/table";
import { Button, Input, PageHeader, Panel, ScoreChip, Select } from "../components/ui";
import { formatCount, formatMoney, formatPercent, humanize, titleCase } from "../lib/format";

const PAGE_SIZE = 25;
const COLS = 7;

export function CustomersPage() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const band = (params.get("band") as Band) || undefined;
  const page = Number(params.get("page") || 1);
  const [search, setSearch] = useState(q);
  const [exporting, setExporting] = useState<string | null>(null);

  // Wait until typing pauses for 300 ms before asking the API (one request, not one per key).
  useEffect(() => {
    const timer = setTimeout(() => {
      if (search === q) return;
      const next = new URLSearchParams(params);
      if (search) next.set("q", search);
      else next.delete("q");
      next.delete("page");
      setParams(next, { replace: true });
    }, 300);
    return () => clearTimeout(timer);
  }, [search, q, params, setParams]);

  const customers = useCustomers({ q: q || undefined, band, page, size: PAGE_SIZE });

  function setParam(key: string, value: string | null) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "page") next.delete("page");
    setParams(next);
  }

  async function exportCsv() {
    setExporting("Preparing file...");
    try {
      await download("/export/flagged.csv", "returnguard-high-risk-customers.csv");
      setExporting(null);
    } catch (err) {
      setExporting(err instanceof Error ? err.message : "Download failed.");
    }
  }

  return (
    <>
      <PageHeader title="Customers">
        <div className="flex items-center gap-3">
          {exporting && <span className="text-[13px] text-muted">{exporting}</span>}
          <Button onClick={() => void exportCsv()}>
            <Download size={14} strokeWidth={1.75} aria-hidden="true" />
            High-risk customers (CSV)
          </Button>
        </div>
      </PageHeader>

      <Panel>
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2.5">
          <div className="relative">
            <Search
              size={14}
              strokeWidth={1.75}
              className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-muted"
              aria-hidden="true"
            />
            <label htmlFor="q" className="sr-only">
              Search by name or email
            </label>
            <Input
              id="q"
              type="search"
              placeholder="Name or email"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-64 pl-8"
            />
          </div>
          <label htmlFor="band" className="sr-only">
            Risk band
          </label>
          <Select id="band" value={band ?? ""} onChange={(e) => setParam("band", e.target.value || null)}>
            <option value="">Any risk</option>
            <option value="high">High risk</option>
            <option value="medium">Medium risk</option>
            <option value="low">Low risk</option>
          </Select>
          <span className="ml-auto text-xs text-muted">Sorted by latest score, highest first</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead className="border-b border-line bg-page/60">
              <tr>
                <th className={th}>Latest score</th>
                <th className={th}>Customer</th>
                <th className={th}>City</th>
                <th className={thNum}>Orders</th>
                <th className={thNum}>Returns</th>
                <th className={thNum}>Refunded</th>
                <th className={th}>Returns most</th>
              </tr>
            </thead>
            <tbody className={customers.isPlaceholderData ? "opacity-60" : undefined}>
              {customers.isPending && <SkeletonRows cols={COLS} />}
              {customers.isError && (
                <FullRow cols={COLS}>
                  <ErrorState error={customers.error} onRetry={() => void customers.refetch()} />
                </FullRow>
              )}
              {customers.isSuccess && customers.data.items.length === 0 && (
                <FullRow cols={COLS}>
                  <EmptyState title={q ? `No customer matches "${q}"` : "No customers match"}>
                    Search looks inside names and emails. Try part of a surname.
                  </EmptyState>
                </FullRow>
              )}
              {customers.data?.items.map((c) => (
                <tr
                  key={c.id}
                  tabIndex={0}
                  className={clickableRow}
                  onClick={() => navigate(`/customers/${c.id}`)}
                  onKeyDown={(e) => e.key === "Enter" && navigate(`/customers/${c.id}`)}
                >
                  <td className={td}>
                    <ScoreChip score={c.latest_score} band={c.latest_band} />
                  </td>
                  <td className={`${td} max-w-[260px]`}>
                    <div className="truncate font-medium">{c.name}</div>
                    <div className="truncate text-xs text-muted">{c.email}</div>
                  </td>
                  <td className={`${td} whitespace-nowrap`}>
                    {titleCase(c.city)}, {c.state.toUpperCase()}
                  </td>
                  <td className={tdNum}>{formatCount(c.orders_count)}</td>
                  <td className={tdNum}>
                    {formatCount(c.returns_count)}
                    <span className="ml-1.5 text-xs text-muted">{formatPercent(c.return_ratio)}</span>
                  </td>
                  <td className={tdNum}>{formatMoney(c.refund_total)}</td>
                  <td className={td}>{c.top_return_category ? humanize(c.top_return_category) : <span className="text-muted">None</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {customers.data && customers.data.total > 0 && (
          <Pagination page={page} size={PAGE_SIZE} total={customers.data.total} onPage={(p) => setParam("page", String(p))} />
        )}
      </Panel>
    </>
  );
}
