import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Copy,
  Download,
  FileSpreadsheet,
  ListChecks,
  Package,
  PackageCheck,
  Truck,
  UploadCloud,
  XCircle,
} from "lucide-react";
import { Link } from "react-router-dom";
import {
  confirmFlyerImport,
  confirmOrderImport,
  confirmStatusImport,
  downloadFlyerImportTemplate,
  downloadOrderImportTemplate,
  downloadStatusImportTemplate,
  previewFlyerImport,
  previewOrderImport,
  previewStatusImport,
} from "../services/orders";
import { companies, platforms, users } from "../services/resources";
import { exportMonthlySummary, monthLabel } from "../services/reports";
import { triggerDownload } from "../services/api";
import { PageHeader } from "../components/PageHeader";
import { DownloadTemplateButton, ErrorTable, FileDropzone, SummaryStat } from "../components/ImportPreviewParts";

/** Icon + colored badge + short blurb above a tab's form - the same visual language as a
 * Dashboard chart card's heading, so the three import flows read as distinct, deliberate
 * tools rather than three copies of the same plain form. */
function SectionIntro({ icon: Icon, tone, title, children }) {
  return (
    <div className="section-intro">
      <div className={`section-intro-icon${tone ? ` section-intro-icon-${tone}` : ""}`}>
        <Icon size={18} />
      </div>
      <div>
        <h3>{title}</h3>
        <p>{children}</p>
      </div>
    </div>
  );
}

/** One-click summary download - for the file that was just uploaded (batchId) or a whole month
 * it touched (month). The report is computed live from the same table, so it already includes
 * the rows that were just confirmed. */
function SummaryDownloadButton({ label, month, batchId, primary = true }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function handle() {
    setBusy(true);
    setError("");
    try {
      const { blob, filename } = await exportMonthlySummary({ month, batchId });
      triggerDownload(blob, filename);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button type="button" className={`btn btn-sm${primary ? " btn-primary" : ""}`} onClick={handle} disabled={busy}>
        {busy ? <span className="spinner" /> : <Download size={13} />} {label}
      </button>
      {error && <span className="text-muted" style={{ color: "var(--danger)", fontSize: 12 }}>{error}</span>}
    </>
  );
}

function OrdersImportTab() {
  const queryClient = useQueryClient();
  const [file, setFile] = useState(null);
  const [platformId, setPlatformId] = useState("");
  const [defaultOrderedBy, setDefaultOrderedBy] = useState("");
  const [companyId, setCompanyId] = useState("");
  const [orderSource, setOrderSource] = useState("Manual");
  const [preview, setPreview] = useState(null);
  const [confirmResult, setConfirmResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const { data: platformOpts } = useQuery({ queryKey: ["platforms-all"], queryFn: () => platforms.list({ page_size: 200, active_only: true }) });
  const { data: userOpts } = useQuery({ queryKey: ["users-all"], queryFn: () => users.list({ page_size: 200, active_only: true }) });
  const { data: companyOpts } = useQuery({ queryKey: ["companies-all"], queryFn: () => companies.list({ page_size: 200, active_only: true }) });

  async function handlePreview(e) {
    e.preventDefault();
    setError("");
    setConfirmResult(null);
    if (!file) {
      setError("Choose a file first.");
      return;
    }
    setBusy(true);
    try {
      const result = await previewOrderImport({
        file,
        defaultPlatformId: platformId,
        defaultOrderedBy,
        defaultCompanyId: companyId,
        orderSource,
      });
      setPreview(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirm() {
    setBusy(true);
    setError("");
    try {
      const result = await confirmOrderImport(preview.import_token);
      setConfirmResult(result);
      setPreview(null);
      setFile(null);
      // The new orders change what the Monthly Summary offers (months, uploads, numbers), the
      // Orders list/totals, and Fund Balance (new spend against whatever Company/Bank/Card
      // each row resolved to) - every screen that reads orders needs to see these, not just
      // Monthly Summary, or they keep showing pre-import numbers until some other navigation
      // happens to refetch them.
      queryClient.invalidateQueries({ queryKey: ["summary-months"] });
      queryClient.invalidateQueries({ queryKey: ["summary-uploads"] });
      queryClient.invalidateQueries({ queryKey: ["monthly-summary"] });
      queryClient.invalidateQueries({ queryKey: ["orders"] });
      queryClient.invalidateQueries({ queryKey: ["orders-totals"] });
      queryClient.invalidateQueries({ queryKey: ["fund-balance"] });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <SectionIntro icon={UploadCloud} title="Orders Import">
        Upload the combined daily order file. Every row is validated first — unknown products, unknown
        employees, and duplicate Order IDs are reported before anything touches the database. Give each
        line's exact <b>Delivered / Cancel / Intransit Qty</b> split (they must add up to Quantity) — a
        line not yet shipped puts its whole Quantity under Intransit Qty.
      </SectionIntro>

      <div style={{ marginBottom: 16 }}>
        <DownloadTemplateButton onDownload={downloadOrderImportTemplate} />
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {confirmResult && (
        <div className="alert alert-success">
          <div>Imported {confirmResult.inserted} order line(s) successfully.</div>
          {confirmResult.batch_id != null && (
            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, marginTop: 10 }}>
              <span style={{ fontSize: 12.5 }}>Summary of {confirmResult.file_name}:</span>
              <SummaryDownloadButton label="Download summary" batchId={confirmResult.batch_id} />
              <Link to={`/reports?batch=${confirmResult.batch_id}`} className="btn btn-sm">
                <FileSpreadsheet size={13} /> View on screen
              </Link>
            </div>
          )}
          {confirmResult.warnings?.length > 0 && (
            <div className="alert alert-warning" style={{ marginTop: 10 }}>
              {confirmResult.warnings.map((warning) => (
                <div key={warning}>{warning}</div>
              ))}
            </div>
          )}
          {confirmResult.months?.length > 0 && (
            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, marginTop: 8 }}>
              <span style={{ fontSize: 12.5 }}>Whole month, including earlier uploads:</span>
              {confirmResult.months.map((m) => (
                <SummaryDownloadButton key={m} label={monthLabel(m)} month={m} primary={false} />
              ))}
            </div>
          )}
        </div>
      )}

      <form onSubmit={handlePreview} className="card card-pad">
        <div className="form-grid" style={{ marginBottom: 16 }}>
          <div className="field">
            <label>Default Platform</label>
            <select value={platformId} onChange={(e) => setPlatformId(e.target.value)}>
              <option value="">None</option>
              {platformOpts?.items.map((p) => <option key={p.platform_id} value={p.platform_id}>{p.platform_name}</option>)}
            </select>
            <span className="hint">Used for rows where the "Platform" column is blank. Leave as None if every row names its own platform.</span>
          </div>
          <div className="field">
            <label>Default "Order By" employee</label>
            <select value={defaultOrderedBy} onChange={(e) => setDefaultOrderedBy(e.target.value)}>
              <option value="">None</option>
              {userOpts?.items.map((u) => <option key={u.user_id} value={u.user_id}>{u.name}</option>)}
            </select>
            <span className="hint">Used for rows where the "Order By" column is blank.</span>
          </div>
          <div className="field">
            <label>Default Company</label>
            <select value={companyId} onChange={(e) => setCompanyId(e.target.value)}>
              <option value="">None</option>
              {companyOpts?.items.map((c) => <option key={c.company_id} value={c.company_id}>{c.company_name}</option>)}
            </select>
            <span className="hint">Applies to every row unless the file has its own Company column. Required for Card/RTGS rows.</span>
          </div>
          <div className="field">
            <label>Order Source</label>
            <select value={orderSource} onChange={(e) => setOrderSource(e.target.value)}>
              <option value="Manual">Manual</option>
              <option value="Automation">Automation</option>
            </select>
          </div>
        </div>

        <div className="field" style={{ marginBottom: 16 }}>
          <label>Excel File *</label>
          <FileDropzone file={file} onFileChange={setFile} />
        </div>

        <button className="btn btn-primary" type="submit" disabled={busy || !file}>
          {busy ? <span className="spinner" /> : <UploadCloud size={15} />} Preview Import
        </button>
      </form>

      {preview && (
        <>
          <div className="stat-grid" style={{ marginTop: 20 }}>
            <SummaryStat
              label="Total Rows"
              value={preview.total_rows}
              icon={Package}
              note={
                preview.file_row_count !== preview.total_rows
                  ? `${preview.file_row_count} rows in file - some name more than one product`
                  : undefined
              }
            />
            <SummaryStat label="Valid Rows" value={preview.valid_rows} tone="success" icon={CheckCircle2} />
            <SummaryStat label="Errors" value={preview.error_rows} tone="danger" icon={XCircle} />
            <SummaryStat label="Duplicates" value={preview.duplicate_rows} tone="warning" icon={Copy} />
          </div>

          <button className="btn btn-primary" disabled={busy || preview.valid_rows === 0} onClick={handleConfirm}>
            {busy ? <span className="spinner" /> : `Confirm & Insert ${preview.valid_rows} Orders`}
          </button>

          <ErrorTable rows={preview.errors} title="Rows with errors (not imported)" />
          <ErrorTable rows={preview.duplicates} title="Duplicate Order IDs (not imported)" />
        </>
      )}
    </div>
  );
}

function StatusImportTab() {
  const queryClient = useQueryClient();
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [confirmResult, setConfirmResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function handlePreview(e) {
    e.preventDefault();
    setError("");
    setConfirmResult(null);
    if (!file) {
      setError("Choose a file first.");
      return;
    }
    setBusy(true);
    try {
      const result = await previewStatusImport(file);
      setPreview(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirm() {
    setBusy(true);
    setError("");
    try {
      const result = await confirmStatusImport(preview.import_token);
      setConfirmResult(result);
      setPreview(null);
      setFile(null);
      // A status change (e.g. to Cancelled/Delivered) changes what Fund Balance's
      // consumed/refunded show for that order's Company/Bank/Card (see REFUNDED_STATUSES in
      // analytics.py), plus the Orders list/totals and Monthly Summary's delivered/cancelled
      // counts - none of these were being told to refetch, so they kept showing pre-update
      // numbers until some unrelated navigation happened to refresh them.
      queryClient.invalidateQueries({ queryKey: ["orders"] });
      queryClient.invalidateQueries({ queryKey: ["orders-totals"] });
      queryClient.invalidateQueries({ queryKey: ["fund-balance"] });
      queryClient.invalidateQueries({ queryKey: ["summary-months"] });
      queryClient.invalidateQueries({ queryKey: ["summary-uploads"] });
      queryClient.invalidateQueries({ queryKey: ["monthly-summary"] });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <SectionIntro icon={ListChecks} tone="warning" title="Status Update Import">
        Upload a small file with <b>Order ID</b>, <b>Delivered Qty</b>, <b>Cancel Qty</b>, and <b>Intransit Qty</b>
        columns to move orders from Placed to their real outcome — after the fact, once you know it. Give the
        exact split of each order's quantity across the three (blank counts as 0); they must add up exactly
        to that order's total quantity, even for a simple fully-Delivered or fully-Cancelled order. It's split
        into separate lines automatically. Re-uploading an order later fully replaces its previous split with
        the new one.
      </SectionIntro>

      <div style={{ marginBottom: 16 }}>
        <DownloadTemplateButton onDownload={downloadStatusImportTemplate} />
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {confirmResult && (
        <div className="alert alert-success">
          <CheckCircle2 size={15} style={{ verticalAlign: -2, marginRight: 6 }} />
          Updated {confirmResult.updated} order line(s) across {confirmResult.split_orders} order(s).
        </div>
      )}

      <form onSubmit={handlePreview} className="card card-pad">
        <div className="field" style={{ marginBottom: 16 }}>
          <label>Excel File *</label>
          <FileDropzone file={file} onFileChange={setFile} label="Drag & drop your Status Update file here" />
        </div>
        <button className="btn btn-primary" type="submit" disabled={busy || !file}>
          {busy ? <span className="spinner" /> : <UploadCloud size={15} />} Preview Status Update
        </button>
      </form>

      {preview && (
        <>
          <div className="stat-grid" style={{ marginTop: 20 }}>
            <SummaryStat label="Total Rows" value={preview.total_rows} icon={Package} />
            <SummaryStat label="Matched" value={preview.matched_rows} tone="success" icon={CheckCircle2} />
            <SummaryStat label="Unmatched" value={preview.unmatched_rows} tone="danger" icon={XCircle} />
          </div>

          <button className="btn btn-primary" disabled={busy || preview.matched_rows === 0} onClick={handleConfirm}>
            {busy ? <span className="spinner" /> : `Confirm & Update ${preview.matched_rows} Orders`}
          </button>

          <ErrorTable rows={preview.unmatched} title="Rows that couldn't be matched" />
        </>
      )}
    </div>
  );
}

function FlyerRowsTable({ rows, title, columns }) {
  if (!rows || rows.length === 0) return null;
  return (
    <div className="card card-pad" style={{ marginTop: 16 }}>
      <h4 style={{ marginBottom: 10 }}>{title}</h4>
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th style={{ width: 70 }}>Row</th>
              {columns.map(([, label]) => (
                <th key={label}>{label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.row_number}>
                <td>{r.row_number}</td>
                {columns.map(([key, label]) => (
                  <td key={label} className={key === "note" ? "text-danger" : undefined}>
                    {Array.isArray(r[key]) ? r[key].join(", ") : r[key] ?? "-"}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function FlyerImportTab() {
  const queryClient = useQueryClient();
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [confirmResult, setConfirmResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function handlePreview(e) {
    e.preventDefault();
    setError("");
    setConfirmResult(null);
    if (!file) {
      setError("Choose a file first.");
      return;
    }
    setBusy(true);
    try {
      const result = await previewFlyerImport(file);
      setPreview(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirm() {
    setBusy(true);
    setError("");
    try {
      const result = await confirmFlyerImport(preview.import_token);
      setConfirmResult(result);
      setPreview(null);
      setFile(null);
      // Confirming moves matched orders toward Delivered/Partially Delivered and records
      // delivery units - Orders' status column and Monthly Summary's delivered/intransit
      // counts both read that, so both need to refetch rather than show the pre-upload state.
      queryClient.invalidateQueries({ queryKey: ["orders"] });
      queryClient.invalidateQueries({ queryKey: ["summary-months"] });
      queryClient.invalidateQueries({ queryKey: ["summary-uploads"] });
      queryClient.invalidateQueries({ queryKey: ["monthly-summary"] });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <SectionIntro icon={Truck} tone="info" title="Flyer / Tracking Update">
        Upload a courier's post-order tracking export (a "flyer") to record which individual units of an
        order have actually arrived. Matched by Tracking ID / Invoice No against what the order was
        imported with — an order needs one of those on file first (see the main Orders template). An order
        for 8 pieces often arrives across several flyer files (4 in this one, 4 next week) — each upload
        adds to what earlier ones already confirmed, so nothing is lost or double-counted, and the order
        only becomes fully Delivered once every unit has been confirmed. Only rows that mean "delivered"
        change anything; every other status is left alone.
      </SectionIntro>

      <div style={{ marginBottom: 16 }}>
        <DownloadTemplateButton onDownload={downloadFlyerImportTemplate} />
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {confirmResult && (
        <div className="alert alert-success">
          <PackageCheck size={15} style={{ verticalAlign: -2, marginRight: 6 }} />
          Recorded {confirmResult.units_recorded} delivered unit{confirmResult.units_recorded === 1 ? "" : "s"} across{" "}
          {confirmResult.updated} order{confirmResult.updated === 1 ? "" : "s"}.
        </div>
      )}

      <form onSubmit={handlePreview} className="card card-pad">
        <div className="field" style={{ marginBottom: 16 }}>
          <label>Excel File *</label>
          <FileDropzone file={file} onFileChange={setFile} label="Drag & drop your flyer / tracking file here" />
        </div>
        <button className="btn btn-primary" type="submit" disabled={busy || !file}>
          {busy ? <span className="spinner" /> : <UploadCloud size={15} />} Preview Flyer
        </button>
      </form>

      {preview && (
        <>
          <p className="text-muted" style={{ marginTop: 16, marginBottom: 4, fontSize: 13 }}>
            Units this file will newly confirm — an order needs <b>every</b> unit confirmed (possibly across
            several flyer files) before it becomes fully Delivered; some confirmed units move it to Partially
            Delivered instead.
          </p>
          <div className="stat-grid" style={{ marginTop: 8 }}>
            <SummaryStat label="Total Rows" value={preview.total_rows} icon={Package} />
            <SummaryStat label="Say Delivered" value={preview.delivered_rows} icon={Truck} />
            <SummaryStat label="New Units to Record" value={preview.new_unit_quantity} tone="success" icon={CheckCircle2} />
            <SummaryStat label="Orders → Delivered" value={preview.orders_now_delivered} tone="success" icon={PackageCheck} />
            <SummaryStat label="Orders → Partially Delivered" value={preview.orders_now_partial} tone="warning" icon={Truck} />
            <SummaryStat label="Already Recorded" value={preview.already_recorded_rows} icon={Copy} />
            <SummaryStat label="Not Found" value={preview.unmatched_rows} tone="danger" icon={XCircle} />
            <SummaryStat label="Needs Review" value={preview.conflict_rows} tone="warning" icon={AlertTriangle} />
            <SummaryStat label="Not a Delivery Status" value={preview.skipped_rows} icon={Package} />
          </div>

          <button className="btn btn-primary" disabled={busy || preview.applied_rows === 0} onClick={handleConfirm}>
            {busy ? <span className="spinner" /> : `Confirm & Record ${preview.new_unit_quantity} Delivered Units`}
          </button>

          <FlyerRowsTable
            rows={preview.conflicts}
            title="Needs review — order already has a different outcome"
            columns={[["tracking_id", "Tracking ID"], ["invoice_no", "Invoice No"], ["matched_orders", "Order ID"], ["note", "Note"]]}
          />
          <FlyerRowsTable
            rows={preview.unmatched}
            title="Not found — no order on file with this Tracking ID / Invoice No"
            columns={[["tracking_id", "Tracking ID"], ["invoice_no", "Invoice No"], ["status", "Status"]]}
          />
          <FlyerRowsTable
            rows={preview.skipped}
            title="Not a delivery status — left untouched"
            columns={[["status", "Status"]]}
          />
        </>
      )}
    </div>
  );
}

const TABS = [
  { key: "orders", label: "Orders Import" },
  { key: "status", label: "Status Update Import" },
  { key: "flyer", label: "Flyer / Tracking Update" },
];

export function ImportPage() {
  const [tab, setTab] = useState("orders");

  return (
    <div className="page">
      <PageHeader icon={UploadCloud} title="Import Excel" description="Validate before anything is written to the database." />

      <div className="tab-bar" style={{ margin: "0 0 18px" }}>
        {TABS.map((t) => (
          <button key={t.key} type="button" className={`tab-button${tab === t.key ? " active" : ""}`} onClick={() => setTab(t.key)}>
            {t.label}
          </button>
        ))}
      </div>

      {tab === "orders" && <OrdersImportTab />}
      {tab === "status" && <StatusImportTab />}
      {tab === "flyer" && <FlyerImportTab />}
    </div>
  );
}
