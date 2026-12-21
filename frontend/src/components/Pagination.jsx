import { ChevronLeft, ChevronRight } from "lucide-react";

export function Pagination({ page, pages, total, pageSize, onPageChange }) {
  if (total === 0) return null;
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(page * pageSize, total);

  return (
    <div className="pagination">
      <span>
        Showing <b>{from}</b>&ndash;<b>{to}</b> of <b>{total}</b>
      </span>
      <div className="pagination-controls">
        <button className="btn btn-sm" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
          <ChevronLeft size={14} /> Prev
        </button>
        <span className="mono">
          Page {page} / {pages}
        </span>
        <button className="btn btn-sm" disabled={page >= pages} onClick={() => onPageChange(page + 1)}>
          Next <ChevronRight size={14} />
        </button>
      </div>
    </div>
  );
}
