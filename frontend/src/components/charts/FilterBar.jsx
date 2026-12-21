import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { RotateCcw, SlidersHorizontal } from "lucide-react";
import { brands, customerTypes, orderStatuses, platforms } from "../../services/resources";

const EMPTY_FILTERS = {
  date_from: "",
  date_to: "",
  platform_id: "",
  brand_id: "",
  order_status_id: "",
  customer_type_id: "",
  order_source: "",
};
const MORE_KEYS = ["brand_id", "order_status_id", "customer_type_id"];

/** Compact BI filter bar: From | To | Platform | Reset, always visible. Brand/Status/Type
 * stay one click away behind "More Filters" instead of crowding the primary bar - the
 * filtering capability is unchanged, just not all shown by default. */
export function FilterBar({ filters, onChange, onReset }) {
  const hasMoreActive = MORE_KEYS.some((k) => filters[k]);
  const [showMore, setShowMore] = useState(hasMoreActive);

  const { data: platformOpts } = useQuery({ queryKey: ["platforms-all"], queryFn: () => platforms.list({ page_size: 100, active_only: true }) });
  const { data: brandOpts } = useQuery({ queryKey: ["brands-all"], queryFn: () => brands.list({ page_size: 200, active_only: true }), enabled: showMore });
  const { data: statusOpts } = useQuery({ queryKey: ["order-statuses-all"], queryFn: () => orderStatuses.list({ page_size: 50, active_only: true }), enabled: showMore });
  const { data: typeOpts } = useQuery({ queryKey: ["customer-types-all"], queryFn: () => customerTypes.list({ page_size: 50, active_only: true }), enabled: showMore });

  const isDefault = Object.entries(filters).every(([k, v]) => (v || "") === (EMPTY_FILTERS[k] || ""));

  return (
    <div className="bi-filter-wrap">
      <div className="filter-bar bi-filter-bar">
        <div className="field">
          <label>From</label>
          <input type="date" value={filters.date_from} onChange={(e) => onChange("date_from", e.target.value)} />
        </div>
        <div className="field">
          <label>To</label>
          <input type="date" value={filters.date_to} onChange={(e) => onChange("date_to", e.target.value)} />
        </div>
        <div className="field">
          <label>Platform</label>
          <select value={filters.platform_id} onChange={(e) => onChange("platform_id", e.target.value)}>
            <option value="">All</option>
            {platformOpts?.items.map((p) => (
              <option key={p.platform_id} value={p.platform_id}>{p.platform_name}</option>
            ))}
          </select>
        </div>
        <div className="field">
          <label>Source</label>
          {/* Manual vs Automation isn't master data - it's a fixed, free-text column on the
              order itself (see excel_import.py), so these two options are hardcoded rather
              than loaded from an API. */}
          <select value={filters.order_source} onChange={(e) => onChange("order_source", e.target.value)}>
            <option value="">All</option>
            <option value="Manual">Manual</option>
            <option value="Automation">Automation</option>
          </select>
        </div>
        <button className={`btn${showMore ? " btn-primary" : ""}`} onClick={() => setShowMore((v) => !v)}>
          <SlidersHorizontal size={14} /> More Filters{hasMoreActive ? ` (${MORE_KEYS.filter((k) => filters[k]).length})` : ""}
        </button>
        <button className="btn" onClick={onReset} disabled={isDefault}>
          <RotateCcw size={14} /> Reset
        </button>
      </div>

      {showMore && (
        <div className="filter-bar bi-filter-bar bi-filter-bar-more">
          <div className="field">
            <label>Brand</label>
            <select value={filters.brand_id} onChange={(e) => onChange("brand_id", e.target.value)}>
              <option value="">All</option>
              {brandOpts?.items.map((b) => (
                <option key={b.brand_id} value={b.brand_id}>{b.brand_name}</option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Status</label>
            <select value={filters.order_status_id} onChange={(e) => onChange("order_status_id", e.target.value)}>
              <option value="">All</option>
              {statusOpts?.items.map((s) => (
                <option key={s.status_id} value={s.status_id}>{s.status_name}</option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Type</label>
            <select value={filters.customer_type_id} onChange={(e) => onChange("customer_type_id", e.target.value)}>
              <option value="">All</option>
              {typeOpts?.items.map((t) => (
                <option key={t.customer_type_id} value={t.customer_type_id}>{t.customer_type}</option>
              ))}
            </select>
          </div>
        </div>
      )}
    </div>
  );
}

export { EMPTY_FILTERS };
