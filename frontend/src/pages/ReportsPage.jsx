import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, CircleDot, Download, PackageCheck, ShoppingCart, Truck, XCircle } from "lucide-react";
import { exportModelDrilldown, exportMonthlySummary, getMonthlySummary, getRecentUploads, getSummaryMonths } from "../services/reports";
import { models, paymentCards, platforms } from "../services/resources";
import { triggerDownload } from "../services/api";
import { PageHeader } from "../components/PageHeader";
import { DataTable } from "../components/DataTable";
import { KPICard } from "../components/charts/KPICard";
import { SearchableSelect } from "../components/SearchableSelect";
import { useAuth } from "../hooks/useAuth";
import { useDebounce } from "../hooks/useDebounce";
import { CAN_EXPORT } from "../utils/roles";
import { categoryColor, statusColor } from "../utils/chartColors";
import { formatCurrency, formatNumber } from "../utils/format";

const num = (key) => (r) => formatNumber(r[key]);
const qty = (key, status) => (r) => <span style={{ color: r[key] > 0 ? statusColor(status) : undefined }}>{formatNumber(r[key])}</span>;

const COLUMNS = [
  { key: "month", header: "Month" },
  { key: "platform", header: "Platform" },
  { key: "gst", header: "GST" },
  { key: "pincode", header: "Pin Code" },
  { key: "model", header: "Model" },
  { key: "color", header: "Color" },
  { key: "rate", header: "Per PC Rate", align: "right", render: num("rate") },
  { key: "order_qty", header: "Order Qty", align: "right", render: num("order_qty") },
  { key: "cancelled_qty", header: "Cancelled/Returned Qty", align: "right", render: qty("cancelled_qty", "Cancelled") },
  { key: "delivered_qty", header: "Delivered Qty", align: "right", render: qty("delivered_qty", "Delivered") },
  { key: "intransit_qty", header: "Intransit Qty", align: "right", render: qty("intransit_qty", "In Transit") },
  { key: "payment_mode", header: "Payment Mode" },
  { key: "payment_bank", header: "Payment Bank" },
  { key: "parent_card_number", header: "Parent Card Number" },
];

function PlatformSummaryCards({ rows }) {
  return (
    <div className="platform-summary-grid">
      {rows.map((r, i) => {
        const total = r.order_qty || 1;
        const segments = [
          ["Delivered", "delivered_qty", "Delivered"],
          ["In Transit", "intransit_qty", "In Transit"],
          ["Cancelled/Returned", "cancelled_qty", "Cancelled"],
        ];
        return (
          <div className="platform-summary-card" key={r.platform}>
            <div className="platform-summary-head">
              <span className="platform-summary-dot" style={{ background: categoryColor(i) }} />
              <span className="platform-summary-name" title={r.platform}>{r.platform}</span>
              <span className="platform-summary-orders">
                {formatNumber(r.order_qty)} <small>units</small>
              </span>
            </div>
            <div className="platform-summary-bar">
              {segments.map(([label, key, colorStatus]) => (
                <span
                  key={key}
                  style={{ width: `${(r[key] / total) * 100}%`, background: statusColor(colorStatus) }}
                  title={`${label}: ${formatNumber(r[key])}`}
                />
              ))}
            </div>
            <div className="platform-summary-stats">
              {segments.map(([label, key, colorStatus]) => (
                <div className="row" key={key}>
                  <span className="dot" style={{ background: statusColor(colorStatus) }} />
                  {label}
                  <b>{formatNumber(r[key])}</b>
                </div>
              ))}
            </div>
            <div className="platform-summary-amount">
              <span>Amount</span>
              <b>{formatCurrency(r.amount)}</b>
            </div>
          </div>
        );
      })}
    </div>
  );
}

const DRILL_DEPTH_WEIGHT = [700, 600, 500];

function ModelDrillRow({ node, depth }) {
  const [open, setOpen] = useState(depth === 0);
  const hasChildren = node.children && node.children.length > 0;
  return (
    <>
      <tr className={`dd-row${hasChildren ? " dd-row-clickable" : ""}`} onClick={() => hasChildren && setOpen((v) => !v)}>
        <td className="dd-label-cell">
          <span className="dd-indent" style={{ width: depth * 20 }} />
          <span className="dd-toggle">
            {hasChildren && <ChevronRight size={14} className={open ? "dd-chevron-open" : ""} />}
          </span>
          <span className="dd-label" style={{ fontWeight: DRILL_DEPTH_WEIGHT[Math.min(depth, 2)] }}>{node.label}</span>
        </td>
        <td className="dd-num">{formatNumber(node.order_qty)}</td>
        <td className="dd-num" style={{ color: node.cancelled_qty > 0 ? statusColor("Cancelled") : undefined }}>
          {formatNumber(node.cancelled_qty)}
        </td>
        <td className="dd-num" style={{ color: node.delivered_qty > 0 ? statusColor("Delivered") : undefined }}>
          {formatNumber(node.delivered_qty)}
        </td>
        <td className="dd-num" style={{ color: node.intransit_qty > 0 ? statusColor("In Transit") : undefined }}>
          {formatNumber(node.intransit_qty)}
        </td>
        <td className="dd-num dd-currency">{formatCurrency(node.amount)}</td>
      </tr>
      {hasChildren && open && node.children.map((child, i) => <ModelDrillRow key={child.label + i} node={child} depth={depth + 1} />)}
    </>
  );
}

/** Platform > B2B/B2C > Model drill-down - click a row to expand into the level beneath it.
 * A parent's own numbers are just its children summed, so collapsing never hides a
 * discrepancy - it's the same totals either way. */
function ModelDrillTable({ nodes }) {
  if (!nodes || nodes.length === 0) return null;
  return (
    <div className="dd-table-wrap">
      <table className="dd-table">
        <thead>
          <tr>
            <th>Platform / Customer Type / Model</th>
            <th className="dd-num">Order Qty</th>
            <th className="dd-num">Cancelled/Returned</th>
            <th className="dd-num">Delivered</th>
            <th className="dd-num">In Transit</th>
            <th className="dd-num">Amount</th>
          </tr>
        </thead>
        <tbody>
          {nodes.map((node, i) => (
            <ModelDrillRow key={node.label + i} node={node} depth={0} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

const TOTALS = [
  ["Order Qty", "order_qty", ShoppingCart, "primary"],
  ["Cancelled/Returned", "cancelled_qty", XCircle, "danger"],
  ["Delivered", "delivered_qty", PackageCheck, "success"],
  ["In Transit", "intransit_qty", Truck, "warning"],
];

export function ReportsPage() {
  const { hasRole } = useAuth();
  const params = new URLSearchParams(window.location.search);
  // Which uploaded file to summarise ("" = every order, however it was entered).
  const [batch, setBatch] = useState(params.get("batch") || "");
  // null = the user hasn't picked yet (fall back to the ?month= link, or the newest month with
  // orders); "" is a real choice - "All months" - and must not be overridden by that default.
  const [picked, setPicked] = useState(params.get("month"));
  const [platformId, setPlatformId] = useState("");
  const [modelId, setModelId] = useState("");
  const [cardId, setCardId] = useState(null);
  const [pincode, setPincode] = useState("");
  const debouncedPincode = useDebounce(pincode);
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState("");
  const [downloadingModel, setDownloadingModel] = useState(false);
  const [downloadModelError, setDownloadModelError] = useState("");

  const { data: months } = useQuery({ queryKey: ["summary-months"], queryFn: getSummaryMonths });

  const { data: uploads } = useQuery({ queryKey: ["summary-uploads"], queryFn: getRecentUploads });
  const { data: platformOpts } = useQuery({
    queryKey: ["platforms-all"],
    queryFn: () => platforms.list({ page_size: 200, active_only: true }),
  });

  // A summary of one uploaded file spans whatever months that file covers, so it defaults to
  // "All months"; the month picker only narrows it further if the user chooses.
  const month = picked ?? (batch ? "" : months?.[0]?.month ?? "");
  const batchId = batch ? Number(batch) : undefined;
  const summaryParams = {
    month: month || undefined,
    batchId,
    platformId: platformId || undefined,
    modelId: modelId || undefined,
    cardId: cardId || undefined,
    pincode: debouncedPincode || undefined,
  };

  const { data: summary, isLoading } = useQuery({
    queryKey: ["monthly-summary", summaryParams],
    queryFn: () => getMonthlySummary(summaryParams),
    enabled: months !== undefined,
  });

  async function handleDownload() {
    setDownloading(true);
    setDownloadError("");
    try {
      const { blob, filename } = await exportMonthlySummary(summaryParams);
      triggerDownload(blob, filename);
    } catch (err) {
      setDownloadError(err.message);
    } finally {
      setDownloading(false);
    }
  }

  async function handleDownloadModel() {
    setDownloadingModel(true);
    setDownloadModelError("");
    try {
      const { blob, filename } = await exportModelDrilldown(summaryParams);
      triggerDownload(blob, filename);
    } catch (err) {
      setDownloadModelError(err.message);
    } finally {
      setDownloadingModel(false);
    }
  }

  return (
    <div className="page">
      <PageHeader
        icon={CircleDot}
        title="Monthly Summary"
        description="Orders rolled up by platform, GST party, product, rate, payment mode and card - computed live, so it's ready the moment an upload is confirmed."
      >
        {hasRole(...CAN_EXPORT) && (
          <button className="btn btn-primary" onClick={handleDownload} disabled={downloading || !summary?.rows.length}>
            {downloading ? <span className="spinner" /> : <Download size={15} />} Download Excel
          </button>
        )}
      </PageHeader>

      {downloadError && <div className="alert alert-danger">{downloadError}</div>}

      {summary && (
        <div className="stat-grid">
          {TOTALS.map(([label, key, Icon, tone]) => (
            <KPICard key={key} label={label} value={formatNumber(summary.totals[key])} icon={Icon} tone={tone} size="sm" />
          ))}
        </div>
      )}

      <div className="filter-bar">
        <div className="field" style={{ minWidth: 300 }}>
          <label>Upload file</label>
          <select value={batch} onChange={(e) => setBatch(e.target.value)}>
            <option value="">All orders</option>
            {uploads?.map((u) => (
              <option key={u.batch_id} value={u.batch_id}>
                {u.file_name} · {new Date(u.uploaded_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })} · {u.row_count} orders
              </option>
            ))}
          </select>
        </div>
        <div className="field" style={{ minWidth: 220 }}>
          <label>Month</label>
          <select value={month} onChange={(e) => setPicked(e.target.value)}>
            <option value="">All months</option>
            {months?.map((m) => (
              <option key={m.month} value={m.month}>{m.label}</option>
            ))}
          </select>
        </div>
        <div className="field">
          <label>Platform</label>
          <select value={platformId} onChange={(e) => setPlatformId(e.target.value)}>
            <option value="">All</option>
            {platformOpts?.items.map((p) => (
              <option key={p.platform_id} value={p.platform_id}>{p.platform_name}</option>
            ))}
          </select>
        </div>
        <div className="field" style={{ minWidth: 220 }}>
          <label>Model</label>
          <SearchableSelect
            value={modelId || null}
            onChange={(v) => setModelId(v || "")}
            resource={models}
            resourceKey="models"
            valueKey="model_id"
            labelFn={(m) => m.model_name}
            placeholder="All"
          />
        </div>
        <div className="field" style={{ minWidth: 220 }}>
          <label>Card</label>
          <SearchableSelect
            value={cardId}
            onChange={(v) => setCardId(v || null)}
            resource={paymentCards}
            resourceKey="payment-cards"
            valueKey="card_id"
            labelFn={(c) => c.card_label}
            placeholder="Search by last 5 digits or label..."
          />
        </div>
        <div className="field">
          <label>Pin Code</label>
          <input value={pincode} onChange={(e) => setPincode(e.target.value)} placeholder="e.g. 122016" />
        </div>
        {(platformId || modelId || cardId || pincode) && (
          <button
            className="btn"
            style={{ alignSelf: "flex-end" }}
            onClick={() => {
              setPlatformId("");
              setModelId("");
              setCardId(null);
              setPincode("");
            }}
          >
            Reset
          </button>
        )}
      </div>

      {summary?.by_platform?.length > 0 && (
        <>
          <h3 className="section-title">Platform-wise Summary</h3>
          <PlatformSummaryCards rows={summary.by_platform} />
        </>
      )}

      {summary?.by_model?.length > 0 && (
        <>
          <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 12 }}>
            <h3 className="section-title">Platform &rsaquo; B2B/B2C &rsaquo; Model</h3>
            {hasRole(...CAN_EXPORT) && (
              <button className="btn" onClick={handleDownloadModel} disabled={downloadingModel}>
                {downloadingModel ? <span className="spinner" /> : <Download size={14} />} Download
              </button>
            )}
          </div>
          {downloadModelError && <div className="alert alert-danger">{downloadModelError}</div>}
          <ModelDrillTable nodes={summary.by_model} />
        </>
      )}

      <h3 className="section-title">Detailed Breakdown</h3>
      <DataTable
        className="table-wrap-tall"
        columns={COLUMNS}
        rows={(summary?.rows || []).map((r, i) => ({ ...r, _key: i }))}
        rowKey="_key"
        loading={isLoading || months === undefined}
        emptyMessage="No orders for this month yet."
      />
    </div>
  );
}
