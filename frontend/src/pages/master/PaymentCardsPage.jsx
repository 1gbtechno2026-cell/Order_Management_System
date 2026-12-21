import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Pencil, Trash2, CheckCircle2, Eye, UploadCloud } from "lucide-react";
import { banks, companies, paymentCards, revealPaymentCard } from "../../services/resources";
import {
  confirmPaymentCardImport,
  downloadPaymentCardImportTemplate,
  previewPaymentCardImport,
} from "../../services/paymentCardImport";
import { PageHeader } from "../../components/PageHeader";
import { DataTable } from "../../components/DataTable";
import { Pagination } from "../../components/Pagination";
import { FormModal } from "../../components/FormModal";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { Modal } from "../../components/Modal";
import { StatusBadge } from "../../components/Badge";
import { DownloadTemplateButton, ErrorTable, FileDropzone, SummaryStat } from "../../components/ImportPreviewParts";
import { useAuth } from "../../hooks/useAuth";
import { useDebounce } from "../../hooks/useDebounce";
import { CAN_IMPORT_PAYMENT_CARDS, CAN_MANAGE_PAYMENT_CARDS } from "../../utils/roles";

function ImportPanel({ onClose }) {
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
      setPreview(await previewPaymentCardImport(file));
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
      const result = await confirmPaymentCardImport(preview.import_token);
      setConfirmResult(result);
      setPreview(null);
      setFile(null);
      queryClient.invalidateQueries({ queryKey: ["payment-cards"] });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card card-pad" style={{ marginBottom: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
        <h4>Bulk Import Payment Cards</h4>
        <button type="button" className="btn btn-sm" onClick={onClose}>
          Close
        </button>
      </div>
      <p className="text-muted" style={{ marginBottom: 12, maxWidth: 640, fontSize: 13 }}>
        Set up your real cards and logins up front - e.g. 2 under ICICI, 14 under HDFC - instead of
        letting them get created one label at a time, the first time an order happens to reference
        one. Never carries a real card number; only a label and its Bank/Company.
      </p>
      <div style={{ marginBottom: 14 }}>
        <DownloadTemplateButton onDownload={downloadPaymentCardImportTemplate} />
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {confirmResult && (
        <>
          <div className="alert alert-success">Imported {confirmResult.inserted} payment cards.</div>
          {confirmResult.warnings?.length > 0 && (
            <div className="alert alert-warning">
              {confirmResult.warnings.map((warning) => (
                <div key={warning}>{warning}</div>
              ))}
            </div>
          )}
        </>
      )}

      <form onSubmit={handlePreview} style={{ marginBottom: 4 }}>
        <div className="field" style={{ marginBottom: 12 }}>
          <label>Excel File *</label>
          <FileDropzone file={file} onFileChange={setFile} label="Drag & drop your payment cards file here" />
        </div>
        <button className="btn btn-primary" type="submit" disabled={busy || !file}>
          {busy ? <span className="spinner" /> : <UploadCloud size={15} />} Preview Import
        </button>
      </form>

      {preview && (
        <>
          <div className="stat-grid" style={{ marginTop: 16 }}>
            <SummaryStat label="Total Rows" value={preview.total_rows} />
            <SummaryStat label="Valid Rows" value={preview.valid_rows} tone="success" />
            <SummaryStat label="Errors" value={preview.error_rows} tone="danger" />
            <SummaryStat label="Duplicates" value={preview.duplicate_rows} tone="warning" />
          </div>

          <button className="btn btn-primary" disabled={busy || preview.valid_rows === 0} onClick={handleConfirm}>
            {busy ? <span className="spinner" /> : `Confirm & Insert ${preview.valid_rows} Cards`}
          </button>

          <ErrorTable rows={preview.errors} title="Rows with errors (not imported)" idField="card_label" idLabel="Card Label" />
          <ErrorTable rows={preview.duplicates} title="Duplicates (not imported)" idField="card_label" idLabel="Card Label" />
        </>
      )}
    </div>
  );
}

const FIELDS = [
  { name: "card_label", label: "Card Label / Nickname", required: true, placeholder: 'e.g. "HDFC Company Card"' },
  { name: "cardholder_name", label: "Cardholder Name" },
  {
    name: "bank_id",
    label: "Bank",
    type: "select",
    optionsFrom: { resource: banks, valueKey: "bank_id", labelKey: "bank_name" },
    hint: "A new Child Card inherits its Parent's bank automatically if left blank here.",
  },
  {
    name: "company_id",
    label: "Company",
    type: "select",
    optionsFrom: { resource: companies, valueKey: "company_id", labelKey: "company_name" },
    hint: "Which of your own business entities this card belongs to. A new Child Card inherits its Parent's company automatically if left blank here.",
  },
  {
    name: "card_number",
    label: "Card Number",
    hint: "Encrypted at rest. Leave blank when editing to keep the existing number.",
  },
  {
    name: "parent_card_id",
    label: "Parent Card (if this is a supplementary/child card)",
    type: "select",
    // Only an actual parent can be picked here - a child card is itself already spent-only,
    // with nothing to hang a further child off.
    optionsFrom: { resource: paymentCards, valueKey: "card_id", labelKey: "card_label", params: () => ({ parents_only: true }) },
  },
  {
    name: "is_floater",
    label: "Floater Card",
    type: "checkbox",
    hint: "Its balance is shared with every other Floater Card at the same Bank - an order on one can draw from a deposit made against another. Leave unchecked for a card whose money stays separate. Only matters on a Parent Card.",
  },
];

export function PaymentCardsPage() {
  const { hasRole } = useAuth();
  // Only Admin adds/edits/deletes a card by hand; everyone who can already see this page
  // can still bulk-import (upload) new ones through the reviewed spreadsheet flow.
  const canManage = hasRole(...CAN_MANAGE_PAYMENT_CARDS);
  const canImport = hasRole(...CAN_IMPORT_PAYMENT_CARDS);
  const queryClient = useQueryClient();

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounce(search);
  const [bankId, setBankId] = useState("");
  const [includeChildren, setIncludeChildren] = useState(false);
  const [editing, setEditing] = useState(null);
  const [disabling, setDisabling] = useState(null);
  const [revealed, setRevealed] = useState(null);
  const [formError, setFormError] = useState("");
  const [parentWarning, setParentWarning] = useState("");
  const [importing, setImporting] = useState(false);
  const [lastResult, setLastResult] = useState(null); // {deleted, disabled, message} from the last delete attempt

  const { data: bankOpts } = useQuery({ queryKey: ["banks-all"], queryFn: () => banks.list({ page_size: 200, active_only: true }) });

  const { data, isLoading } = useQuery({
    queryKey: ["payment-cards", page, debouncedSearch, bankId, includeChildren],
    queryFn: () =>
      paymentCards.list({
        page,
        page_size: 20,
        search: debouncedSearch || undefined,
        bank_id: bankId || undefined,
        parents_only: !includeChildren,
      }),
    placeholderData: keepPreviousData,
  });

  const createMutation = useMutation({
    mutationFn: (values) => paymentCards.create(values),
    onSuccess: (card) => {
      queryClient.invalidateQueries({ queryKey: ["payment-cards"] });
      setEditing(null);
      setFormError("");
      setParentWarning(card?.new_parent_warning || "");
    },
    onError: (err) => setFormError(err.message),
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, values }) => paymentCards.update(id, values),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["payment-cards"] });
      setEditing(null);
      setFormError("");
    },
    onError: (err) => setFormError(err.message),
  });

  const deleteMutation = useMutation({
    mutationFn: (id) => paymentCards.remove(id),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["payment-cards"] });
      setDisabling(null);
      setLastResult(result);
    },
  });

  const revealMutation = useMutation({
    mutationFn: (cardId) => revealPaymentCard(cardId),
    onSuccess: (result) => setRevealed(result.card_number),
  });

  const items = data?.items || [];

  const columns = [
    { key: "card_label", header: "Card Label" },
    {
      key: "card_type",
      header: "Type",
      render: (r) => (
        <span className={`badge ${r.parent_card_id ? "badge-info" : "badge-neutral"}`}>
          {r.parent_card_id ? "Child" : "Parent"}
        </span>
      ),
    },
    { key: "parent_card_label", header: "Parent Card", render: (r) => r.parent_card_label || "-" },
    {
      key: "is_floater",
      header: "Floater",
      render: (r) =>
        !r.parent_card_id && r.is_floater ? (
          <span className="badge badge-success" title="Shares its balance with other Floater cards at the same Bank">
            Floater
          </span>
        ) : (
          "-"
        ),
    },
    { key: "bank_name", header: "Bank", render: (r) => r.bank_name || "-" },
    { key: "company_name", header: "Company", render: (r) => r.company_name || "-" },
    { key: "cardholder_name", header: "Cardholder" },
    { key: "card_last5", header: "Last 5", render: (r) => (r.card_last5 ? `•••• ${r.card_last5}` : "-") },
    { key: "status", header: "Status", render: (r) => <StatusBadge active={r.status} /> },
    {
      key: "actions",
      header: "",
      width: 130,
      render: (r) => (
        <div style={{ display: "flex", gap: 4 }}>
          {r.has_full_number && canManage && (
            <button className="icon-btn" title="Reveal full number (audited)" onClick={() => revealMutation.mutate(r.card_id)}>
              <Eye size={15} />
            </button>
          )}
          {canManage && (
            <button className="icon-btn" title="Edit" onClick={() => setEditing(r)}>
              <Pencil size={15} />
            </button>
          )}
          {canManage &&
            (r.status ? (
              <button
                className="icon-btn"
                title="Delete"
                onClick={() => {
                  setLastResult(null);
                  setDisabling(r);
                }}
              >
                <Trash2 size={15} />
              </button>
            ) : (
              <button className="icon-btn" title="Re-enable" onClick={() => updateMutation.mutate({ id: r.card_id, values: { status: true } })}>
                <CheckCircle2 size={15} />
              </button>
            ))}
        </div>
      ),
    },
  ];

  return (
    <div className="page">
      <PageHeader title="Payment Cards" description="Parent/child cards used to pay platforms. Full numbers are encrypted; only Admins can reveal them, and every reveal is logged.">
        {canImport && (
          <button type="button" className="btn" onClick={() => setImporting((v) => !v)}>
            <UploadCloud size={15} /> {importing ? "Hide Bulk Import" : "Bulk Import from Excel"}
          </button>
        )}
        {canManage && (
          <button className="btn btn-primary" onClick={() => setEditing({})}>
            <Plus size={15} /> Add
          </button>
        )}
      </PageHeader>

      {lastResult && (
        <div className={`alert ${lastResult.deleted ? "alert-success" : "alert-info"}`}>{lastResult.message}</div>
      )}

      {parentWarning && <div className="alert alert-warning">{parentWarning}</div>}

      {importing && <ImportPanel onClose={() => setImporting(false)} />}

      <div className="filter-bar">
        <div className="field" style={{ minWidth: 260 }}>
          <label>Search</label>
          <input value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Search card label..." />
        </div>
        <div className="field" style={{ minWidth: 180 }}>
          <label>Bank</label>
          <select value={bankId} onChange={(e) => { setBankId(e.target.value); setPage(1); }}>
            <option value="">All banks</option>
            {bankOpts?.items.map((b) => <option key={b.bank_id} value={b.bank_id}>{b.bank_name}</option>)}
          </select>
        </div>
        <label className="checkbox-row" style={{ marginBottom: 2 }}>
          <input
            type="checkbox"
            checked={includeChildren}
            onChange={(e) => { setIncludeChildren(e.target.checked); setPage(1); }}
          />
          Include child cards
        </label>
      </div>

      <DataTable columns={columns} rows={items} rowKey="card_id" loading={isLoading} />

      {data && <Pagination page={data.page} pages={data.pages} total={data.total} pageSize={data.page_size} onPageChange={setPage} />}

      {editing && (
        <FormModal
          title={editing.card_id ? "Edit Payment Card" : "Add Payment Card"}
          fields={FIELDS}
          initialValues={editing.card_id ? editing : { status: true }}
          submitting={createMutation.isPending || updateMutation.isPending}
          error={formError}
          onClose={() => { setEditing(null); setFormError(""); }}
          onSubmit={(values) => {
            if (editing.card_id) updateMutation.mutate({ id: editing.card_id, values });
            else createMutation.mutate(values);
          }}
        />
      )}

      {disabling && (
        <ConfirmDialog
          title="Delete card"
          message="Delete this card? If nothing else depends on it, it's removed for good. If it's already used elsewhere (an order, a fund deposit, a child card, its own reveal history, ...), it's disabled instead so that history stays intact - it stops appearing as an option for new orders, and can be re-enabled any time."
          confirmLabel="Delete"
          danger
          busy={deleteMutation.isPending}
          onCancel={() => setDisabling(null)}
          onConfirm={() => deleteMutation.mutate(disabling.card_id)}
        />
      )}

      {revealed && (
        <Modal title="Full Card Number" onClose={() => setRevealed(null)} width="360px">
          <p className="mono" style={{ fontSize: 20, letterSpacing: "0.06em", textAlign: "center", padding: "12px 0" }}>
            {revealed}
          </p>
          <p className="text-muted" style={{ fontSize: 12, textAlign: "center" }}>
            This access has been logged.
          </p>
        </Modal>
      )}
    </div>
  );
}
