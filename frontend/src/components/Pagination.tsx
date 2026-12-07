import { ChevronLeft, ChevronRight } from "lucide-react";
import { formatCount } from "../lib/format";
import { Button } from "./ui";

export function Pagination({
  page,
  size,
  total,
  onPage,
}: {
  page: number;
  size: number;
  total: number;
  onPage: (page: number) => void;
}) {
  const last = Math.max(1, Math.ceil(total / size));
  const from = total === 0 ? 0 : (page - 1) * size + 1;
  const to = Math.min(total, page * size);
  return (
    <nav aria-label="Pages" className="flex items-center justify-between border-t border-line px-3 py-2 text-[13px] text-muted">
      <span className="num">
        {formatCount(from)} to {formatCount(to)} of {formatCount(total)}
      </span>
      <div className="flex items-center gap-1">
        <Button variant="ghost" aria-label="Previous page" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          <ChevronLeft size={16} strokeWidth={1.75} />
        </Button>
        <span className="num px-1">
          {page} / {last}
        </span>
        <Button variant="ghost" aria-label="Next page" disabled={page >= last} onClick={() => onPage(page + 1)}>
          <ChevronRight size={16} strokeWidth={1.75} />
        </Button>
      </div>
    </nav>
  );
}
