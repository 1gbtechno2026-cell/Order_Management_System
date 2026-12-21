import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Plus, Download } from "lucide-react";
import { listOrders, getOrderTotals, exportOrders } from "../services/orders";
import { brands, customerTypes, models, orderStatuses, paymentCards, platforms, variants } from "../services/resources";
import { triggerDownload } from "../services/api";
import { PageHeader } from "../components/PageHeader";
import { DataTable } from "../components/DataTable";
import { Pagination } from "../components/Pagination";
import { SearchableSelect } from "../components/SearchableSelect";
import { OrderStatusBadge, SourceBadge } from "../components/Badge";
import { useAuth } from "../hooks/useAuth";
import { useDebounce } from "../hooks/useDebounce";
import { formatCurrency, formatDate, formatNumber } from "../utils/format";
import { CAN_EXPORT, CAN_WRITE_ORDERS } from "../utils/roles";

const EMPTY_FILTERS = {
  date_from: "",
  date_to: "",
  platform_id: "",
  customer_type_id: "",
  brand_id: "",
  model_id: "",
  variant_id: "",
  order_status_id: "",
  order_source: "",
  card_id: "",
};

export function OrdersPage() {
  const { hasRole } = useAuth();
  const navigate = useNavigate();
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounce(search);
  const [page, setPage] = useState(1);
  const [exporting, setExporting] = useState(false);

  const filterParams = { ...filters, search: debouncedSearch };
  const queryParams = { ...filterParams, page, page_size: 25 };

  const { data, isLoading } = useQuery({
    queryKey: ["orders", queryParams],
    queryFn: () => listOrders(queryParams),
    placeholderData: keepPreviousData,
  });

  // Separate from the paginated list - only depends on the filters, not the page, so
  // paging through results doesn't re-fetch it.
  const { data: totals } = useQuery({
    queryKey: ["orders-totals", filterParams],
    queryFn: () => getOrderTotals(filterParams),
    placeholderData: keepPreviousData,
  });

  const { data: platformOpts } = useQuery({ queryKey: ["platforms-all"], queryFn: () => platforms.list({ page_size: 200, active_only: true }) });
  const { data: customerTypeOpts } = useQuery({ queryKey: ["customer-types-all"], queryFn: () => customerTypes.list({ page_size: 50, active_only: true }) });
  const { data: brandOpts } = useQuery({ queryKey: ["brands-all"], queryFn: () => brands.list({ page_size: 200, active_only: true }) });
  const { data: statusOpts } = useQuery({ queryKey: ["order-statuses-all"], queryFn: () => orderStatuses.list({ page_size: 50, active_only: true }) });

  function updateFilter(key, value) {
    setPage(1);
    setFilters((prev) => {
      const next = { ...prev, [key]: value };
      if (key === "brand_id") {
        next.model_id = "";
        next.variant_id = "";
      }
      if (key === "model_id") {
        next.variant_id = "";
      }
      return next;
    });
  }

  async function handleExport() {
    setExporting(true);
    try {
      const { blob, filename } = await exportOrders(queryParams);
      triggerDownload(blob, filename);
    } finally {
      setExporting(false);
    }
  }

  const columns = [
    { key: "order_id", header: "Order ID" },
    { key: "order_date", header: "Date", render: (r) => formatDate(r.order_date) },
    { key: "platform_name", header: "Platform" },
    { key: "product", header: "Product", render: (r) => `${r.brand_name || ""} ${r.model_name || ""}`.trim() },
    { key: "variant", header: "Variant", render: (r) => `${r.variant_spec || ""} / ${r.color || ""}` },
    { key: "quantity", header: "Qty", render: (r) => formatNumber(r.quantity) },
    { key: "total_amount", header: "Amount", render: (r) => formatCurrency(r.total_amount) },
    { key: "customer_type_name", header: "Type", render: (r) => r.customer_type_name || "-" },
    { key: "order_status_name", header: "Status", render: (r) => <OrderStatusBadge status={r.order_status_name} /> },
    { key: "order_source", header: "Source", render: (r) => <SourceBadge source={r.order_source} /> },
  ];

  return (
    <div className="page">
      <PageHeader title="Orders" description="Search, filter, and manage every order across platforms.">
        {hasRole(...CAN_EXPORT) && (
          <button className="btn" onClick={handleExport} disabled={exporting}>
            {exporting ? <span className="spinner" /> : <Download size={15} />} Export
          </button>
        )}
        {hasRole(...CAN_WRITE_ORDERS) && (
          <button className="btn btn-primary" onClick={() => navigate("/orders/new")}>
            <Plus size={15} /> Add Order
          </button>
        )}
      </PageHeader>

      <div className="filter-bar">
        <div className="field" style={{ minWidth: 220 }}>
          <label>Search Order ID</label>
          <input value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="e.g. ORD-1001" />
        </div>
        <div className="field">
          <label>From</label>
          <input type="date" value={filters.date_from} onChange={(e) => updateFilter("date_from", e.target.value)} />
        </div>
        <div className="field">
          <label>To</label>
          <input type="date" value={filters.date_to} onChange={(e) => updateFilter("date_to", e.target.value)} />
        </div>
        <div className="field">
          <label>Platform</label>
          <select value={filters.platform_id} onChange={(e) => updateFilter("platform_id", e.target.value)}>
            <option value="">All</option>
            {platformOpts?.items.map((p) => <option key={p.platform_id} value={p.platform_id}>{p.platform_name}</option>)}
          </select>
        </div>
        <div className="field">
          <label>Type</label>
          <select value={filters.customer_type_id} onChange={(e) => updateFilter("customer_type_id", e.target.value)}>
            <option value="">All</option>
            {customerTypeOpts?.items.map((c) => <option key={c.customer_type_id} value={c.customer_type_id}>{c.customer_type}</option>)}
          </select>
        </div>
        <div className="field">
          <label>Brand</label>
          <select value={filters.brand_id} onChange={(e) => updateFilter("brand_id", e.target.value)}>
            <option value="">All</option>
            {brandOpts?.items.map((b) => <option key={b.brand_id} value={b.brand_id}>{b.brand_name}</option>)}
          </select>
        </div>
        <div className="field">
          <label>Model</label>
          <SearchableSelect
            value={filters.model_id || null}
            onChange={(v) => updateFilter("model_id", v || "")}
            resource={models}
            resourceKey="models"
            valueKey="model_id"
            labelFn={(m) => m.model_name}
            extraParams={filters.brand_id ? { brand_id: filters.brand_id } : undefined}
            placeholder="All"
          />
        </div>
        <div className="field">
          <label>Variant</label>
          <SearchableSelect
            value={filters.variant_id || null}
            onChange={(v) => updateFilter("variant_id", v || "")}
            resource={variants}
            resourceKey="variants"
            valueKey="variant_id"
            labelFn={(v) => `${v.variant_spec} / ${v.color}${v.sku ? ` · ${v.sku}` : ""}`}
            extraParams={filters.model_id ? { model_id: filters.model_id } : undefined}
            placeholder="All"
          />
        </div>
        <div className="field">
          <label>Status</label>
          <select value={filters.order_status_id} onChange={(e) => updateFilter("order_status_id", e.target.value)}>
            <option value="">All</option>
            {statusOpts?.items.map((s) => <option key={s.status_id} value={s.status_id}>{s.status_name}</option>)}
          </select>
        </div>
        <div className="field" style={{ minWidth: 220 }}>
          <label>Card</label>
          <SearchableSelect
            value={filters.card_id || null}
            onChange={(v) => updateFilter("card_id", v || "")}
            resource={paymentCards}
            resourceKey="payment-cards"
            valueKey="card_id"
            labelFn={(c) => c.card_label}
            placeholder="Search by last 5 digits or label..."
          />
        </div>
        <div className="field">
          <label>Source</label>
          <select value={filters.order_source} onChange={(e) => updateFilter("order_source", e.target.value)}>
            <option value="">All</option>
            <option value="Manual">Manual</option>
            <option value="Automation">Automation</option>
          </select>
        </div>
        <button className="btn" onClick={() => { setFilters(EMPTY_FILTERS); setSearch(""); setPage(1); }}>
          Reset
        </button>
      </div>

      {totals && (
        <div className="filter-summary">
          <span>
            <b>{formatNumber(totals.total_orders)}</b> orders matching these filters
          </span>
          <span>
            Total Quantity: <b>{formatNumber(totals.total_quantity)}</b>
          </span>
          <span>
            Total Amount: <b>{formatCurrency(totals.total_amount)}</b>
          </span>
        </div>
      )}

      <DataTable columns={columns} rows={data?.items || []} rowKey="ordering_id" loading={isLoading} onRowClick={(row) => navigate(`/orders/${row.ordering_id}`)} />

      {data && <Pagination page={data.page} pages={data.pages} total={data.total} pageSize={data.page_size} onPageChange={setPage} />}
    </div>
  );
}
