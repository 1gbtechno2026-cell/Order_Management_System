import { useRef, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDownCircle, ArrowUpCircle, CalendarClock, Download, Landmark, PiggyBank, Pencil, Plus, RotateCcw, Trash2, UploadCloud, Wallet } from "lucide-react";
import {
  confirmFundImport,
  createInwardFund,
  deleteInwardFund,
  downloadFundImportTemplate,
  exportFundBalance,
  exportFundStatement,
  getFundBalance,
  getFundStatement,
  listInwardFunds,
  previewFundImport,
  updateInwardFund,
} from "../services/funds";
import { banks, companies, paymentCards, paymentMethods } from "../services/resources";
import { triggerDownload } from "../services/api";
import { PageHeader } from "../components/PageHeader";
import { DataTable } from "../components/DataTable";
import { Pagination } from "../components/Pagination";
import { FormModal } from "../components/FormModal";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { SearchableSelect } from "../components/SearchableSelect";
import { FundBalanceTree } from "../components/FundBalanceTree";
import { FundStatementTree } from "../components/FundStatementTree";
import { StatCard } from "../components/StatCard";
import { DownloadTemplateButton, ErrorTable, SummaryStat } from "../components/ImportPreviewParts";
import { useAuth } from "../hooks/useAuth";
import { formatCurrency, formatCurrencyCompact, formatDate } from "../utils/format";
import { CAN_DELETE_ORDERS, CAN_EXPORT, CAN_WRITE_ORDERS } from "../utils/roles";

// A function of bankNameById (id -> name) rather than a plain array - the Parent Card
// field's required-ness depends on the selected Bank's NAME (ICICI/INDUSIND), but the form
// only holds that Bank's id, so the lookup has to come from somewhere live.
function buildFields(bankNameById) {
  return [
  {
    name: "company_id",
    label: "Company",
    type: "select",
    required: true,
    optionsFrom: { resource: companies, valueKey: "company_id", labelKey: "company_name" },
  },
  {
    name: "bank_id",
    label: "Bank",
    type: "select",
    required: true,
    optionsFrom: { resource: banks, valueKey: "bank_id", labelKey: "bank_name" },
    hint: "Overridden automatically by the card's own bank below, when one is picked.",
  },
  {
    name: "card_id",
    label: "Parent Card",
    type: "searchable",
    resourceKey: "payment-cards",
    placeholder: "Search by last 5 digits or label...",
    // ICICI and INDUSIND pool every card's deposit into one shared balance - a deposit
    // entered there with no card at all becomes a "No Card Recorded" bucket that the
    // per-card Fund Balance view can't show money for correctly (its Inward/Balance columns
    // are hidden bank-wide for those two banks, on the assumption every row there is a real
    // floater card's own, always-zero figures - see FundBalanceTree.jsx). The backend
    // enforces this too (app/routes/funds.py::_require_card_for_pooled_bank) - this is just
    // the same rule shown before you hit Save instead of after.
    required: (values) => ["ICICI", "INDUSIND"].includes(bankNameById[values.bank_id]),
    optionsFrom: {
      resource: paymentCards,
      valueKey: "card_id",
      labelKey: "card_label",
      // Parent cards only - a child/virtual card is spun up from its parent purely to spend
      // with, and leaves no trace of its own to deposit into; only the physical parent (or
      // the bank account itself) is ever actually topped up. Narrowed further to the
      // selected Bank once one's picked, so this list is never "every card in the company."
      params: (values) => ({ parents_only: true, bank_id: values.bank_id || undefined }),
    },
    hint: "Which specific card or login this deposit topped up, e.g. \"this went into ICICI Parent Card XYZ\". Required for ICICI/INDUSIND (their cards pool into one balance, so an untagged deposit there can't be shown correctly); optional for any other bank. Search by the card's last 5 digits if you know them.",
  },
  {
    name: "payment_method_id",
    label: "Payment Mode",
    type: "select",
    required: true,
    optionsFrom: { resource: paymentMethods, valueKey: "payment_method_id", labelKey: "method_name" },
  },
  { name: "amount", label: "Amount", type: "number", step: "0.01", required: true },
  { name: "fund_date", label: "Date", type: "date", required: true },
  {
    name: "is_opening_balance",
    label: "This is an Opening Balance",
    type: "checkbox",
    hint: "Only for a Company/Bank/Card that has no deposit or order history yet - e.g. you're setting this up for the first time. It's stored as an ordinary deposit, so every month from this date onward automatically carries it forward as that month's Opening Balance - see the Monthly Statement tab.",
  },
    { name: "reference_no", label: "Reference No.", placeholder: "UTR / RTGS reference" },
    { name: "remarks", label: "Remarks", type: "textarea" },
  ];
}

function LedgerTab() {
  const { hasRole } = useAuth();
  const canWrite = hasRole(...CAN_WRITE_ORDERS);
  const canDelete = hasRole(...CAN_DELETE_ORDERS);
  const queryClient = useQueryClient();

  const [page, setPage] = useState(1);
  const [cardId, setCardId] = useState(null);
  const [editing, setEditing] = useState(null);
  const [deleting, setDeleting] = useState(null);
  const [formError, setFormError] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["inward-funds", page, cardId],
    queryFn: () => listInwardFunds({ page, page_size: 20, card_id: cardId || undefined }),
    placeholderData: keepPreviousData,
  });

  // For the Parent Card field's required-ness - it only needs to know ICICI/INDUSIND's ids,
  // but the bank list is small and already shared with the Bank select field's own query.
  const { data: bankList } = useQuery({
    queryKey: ["form-options", "bank_id", undefined],
    queryFn: () => banks.list({ page_size: 500, active_only: true }),
    staleTime: 30_000,
  });
  const bankNameById = Object.fromEntries((bankList?.items || []).map((b) => [b.bank_id, b.bank_name]));
  const fields = buildFields(bankNameById);

  const createMutation = useMutation({
    mutationFn: (values) => createInwardFund(values),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["inward-funds"] });
      queryClient.invalidateQueries({ queryKey: ["fund-balance"] });
      setEditing(null);
      setFormError("");
    },
    onError: (err) => setFormError(err.message),
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, values }) => updateInwardFund(id, values),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["inward-funds"] });
      queryClient.invalidateQueries({ queryKey: ["fund-balance"] });
      setEditing(null);
      setFormError("");
    },
    onError: (err) => setFormError(err.message),
  });

  const deleteMutation = useMutation({
    mutationFn: (id) => deleteInwardFund(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["inward-funds"] });
      queryClient.invalidateQueries({ queryKey: ["fund-balance"] });
      setDeleting(null);
    },
  });

  function toPayload(values) {
    return {
      company_id: Number(values.company_id),
      bank_id: Number(values.bank_id),
      card_id: values.card_id ? Number(values.card_id) : null,
      payment_method_id: Number(values.payment_method_id),
      amount: Number(values.amount),
      fund_date: values.fund_date,
      is_opening_balance: !!values.is_opening_balance,
      reference_no: values.reference_no || null,
      remarks: values.remarks || null,
    };
  }

  const items = data?.items || [];

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", gap: 12, marginBottom: 12 }}>
        <div className="field" style={{ minWidth: 260 }}>
          <label>Filter by Card</label>
          <SearchableSelect
            value={cardId}
            onChange={(v) => {
              setCardId(v || null);
              setPage(1);
            }}
            resource={paymentCards}
            resourceKey="payment-cards"
            valueKey="card_id"
            labelFn={(c) => c.card_label}
            placeholder="Search by last 5 digits or label..."
          />
        </div>
        {canWrite && (
          <button className="btn btn-primary" onClick={() => setEditing({})}>
            <Plus size={15} /> Add Inward Entry
          </button>
        )}
      </div>

      <DataTable
        columns={[
          { key: "company_name", header: "Company" },
          { key: "bank_name", header: "Bank" },
          { key: "card_label", header: "Parent Card", render: (r) => r.card_label || "-" },
          { key: "method_name", header: "Payment Mode" },
          {
            key: "amount",
            header: "Amount",
            render: (r) => (
              <>
                {formatCurrency(r.amount)}
                {r.is_opening_balance && (
                  <span className="tree-chip" style={{ marginLeft: 6 }}>
                    Opening Balance
                  </span>
                )}
              </>
            ),
          },
          { key: "fund_date", header: "Date", render: (r) => formatDate(r.fund_date) },
          { key: "reference_no", header: "Reference No.", render: (r) => r.reference_no || "-" },
          { key: "remarks", header: "Remarks", render: (r) => r.remarks || "-" },
          ...(canWrite || canDelete
            ? [
                {
                  key: "actions",
                  header: "",
                  width: 90,
                  render: (r) => (
                    <div style={{ display: "flex", gap: 4 }}>
                      {canWrite && (
                        <button className="icon-btn" title="Edit" onClick={() => setEditing(r)}>
                          <Pencil size={15} />
                        </button>
                      )}
                      {canDelete && (
                        <button className="icon-btn" title="Delete" onClick={() => setDeleting(r)}>
                          <Trash2 size={15} />
                        </button>
                      )}
                    </div>
                  ),
                },
              ]
            : []),
        ]}
        rows={items}
        rowKey="inward_id"
        loading={isLoading}
        emptyMessage="No inward fund entries yet."
      />

      {data && (
        <Pagination page={data.page} pages={data.pages} total={data.total} pageSize={data.page_size} onPageChange={setPage} />
      )}

      {editing && (
        <FormModal
          title={editing.inward_id ? "Edit Inward Entry" : "Add Inward Entry"}
          fields={fields}
          initialValues={editing.inward_id ? editing : { fund_date: new Date().toISOString().slice(0, 10) }}
          submitting={createMutation.isPending || updateMutation.isPending}
          error={formError}
          onClose={() => {
            setEditing(null);
            setFormError("");
          }}
          onSubmit={(values) => {
            const payload = toPayload(values);
            if (editing.inward_id) updateMutation.mutate({ id: editing.inward_id, values: payload });
            else createMutation.mutate(payload);
          }}
        />
      )}

      {deleting && (
        <ConfirmDialog
          title="Delete inward entry"
          message={`Permanently delete this ${formatCurrency(deleting.amount)} entry? This can't be undone.`}
          confirmLabel="Delete"
          danger
          busy={deleteMutation.isPending}
          onCancel={() => setDeleting(null)}
          onConfirm={() => deleteMutation.mutate(deleting.inward_id)}
        />
      )}
    </div>
  );
}

function BulkImportTab() {
  const queryClient = useQueryClient();
  const fileRef = useRef(null);
  const [preview, setPreview] = useState(null);
  const [confirmResult, setConfirmResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function handlePreview(e) {
    e.preventDefault();
    setError("");
    setConfirmResult(null);
    const file = fileRef.current?.files?.[0];
    if (!file) {
      setError("Choose a file first.");
      return;
    }
    setBusy(true);
    try {
      setPreview(await previewFundImport(file));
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
      const result = await confirmFundImport(preview.import_token);
      setConfirmResult(result);
      setPreview(null);
      queryClient.invalidateQueries({ queryKey: ["inward-funds"] });
      queryClient.invalidateQueries({ queryKey: ["fund-balance"] });
      if (fileRef.current) fileRef.current.value = "";
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <p className="text-muted" style={{ marginBottom: 12, maxWidth: 640 }}>
        Upload many deposits at once. Every row is validated first — Company, Bank, and Payment Mode must
        already exist under Master Data before a row can be imported.
      </p>

      <div style={{ marginBottom: 16 }}>
        <DownloadTemplateButton onDownload={downloadFundImportTemplate} />
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {confirmResult && <div className="alert alert-success">Imported {confirmResult.inserted} inward entries.</div>}

      <form onSubmit={handlePreview} className="card card-pad">
        <div className="field" style={{ marginBottom: 16 }}>
          <label>Excel File *</label>
          <input ref={fileRef} type="file" accept=".xlsx,.xls" />
        </div>
        <button className="btn btn-primary" type="submit" disabled={busy}>
          {busy ? <span className="spinner" /> : <UploadCloud size={15} />} Preview Import
        </button>
      </form>

      {preview && (
        <>
          <div className="stat-grid" style={{ marginTop: 20 }}>
            <SummaryStat label="Total Rows" value={preview.total_rows} />
            <SummaryStat label="Valid Rows" value={preview.valid_rows} tone="success" />
            <SummaryStat label="Errors" value={preview.error_rows} tone="danger" />
          </div>

          <button className="btn btn-primary" disabled={busy || preview.valid_rows === 0} onClick={handleConfirm}>
            {busy ? <span className="spinner" /> : `Confirm & Insert ${preview.valid_rows} Entries`}
          </button>

          <ErrorTable rows={preview.errors} title="Rows with errors (not imported)" />
        </>
      )}
    </div>
  );
}

function BalanceTab() {
  const { hasRole } = useAuth();
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [orderSource, setOrderSource] = useState("");
  const [exporting, setExporting] = useState(false);

  const range = {};
  if (dateFrom) range.date_from = dateFrom;
  if (dateTo) range.date_to = dateTo;
  if (orderSource) range.order_source = orderSource;

  const { data: tree, isLoading } = useQuery({
    queryKey: ["fund-balance", dateFrom, dateTo, orderSource],
    queryFn: () => getFundBalance(Object.keys(range).length ? range : undefined),
  });

  async function handleExport() {
    setExporting(true);
    try {
      const { blob, filename } = await exportFundBalance(Object.keys(range).length ? range : undefined);
      triggerDownload(blob, filename);
    } finally {
      setExporting(false);
    }
  }

  const totals = (tree || []).reduce(
    (acc, c) => ({
      inward: acc.inward + c.inward,
      consumed: acc.consumed + c.consumed,
      refunded: acc.refunded + (c.refunded || 0),
      balance: acc.balance + c.balance,
    }),
    { inward: 0, consumed: 0, refunded: 0, balance: 0 }
  );

  return (
    <div>
      <div className="filter-bar">
        <div className="field">
          <label>From</label>
          <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
        </div>
        <div className="field">
          <label>To</label>
          <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
          <span className="hint">Leave both blank for the all-time balance.</span>
        </div>
        <div className="field">
          <label>Source</label>
          <select value={orderSource} onChange={(e) => setOrderSource(e.target.value)}>
            <option value="">All</option>
            <option value="Manual">Manual</option>
            <option value="Automation">Automation</option>
          </select>
          {orderSource && (
            <span className="hint">
              Deposited/Balance still show the full total - only Spent/Refunded are narrowed to {orderSource} orders.
            </span>
          )}
        </div>
        {hasRole(...CAN_EXPORT) && (
          <button className="btn" style={{ alignSelf: "flex-end" }} onClick={handleExport} disabled={exporting}>
            {exporting ? <span className="spinner" /> : <Download size={14} />} Download Report
          </button>
        )}
      </div>

      {!isLoading && tree && (
        <div className="stat-grid" style={{ marginBottom: 18 }}>
          <StatCard
            label="Total Deposited"
            value={formatCurrencyCompact(totals.inward)}
            title={formatCurrency(totals.inward)}
            icon={ArrowDownCircle}
            tone="success"
          />
          <StatCard
            label="Total Spent"
            value={formatCurrencyCompact(totals.consumed)}
            title={formatCurrency(totals.consumed)}
            icon={ArrowUpCircle}
            tone="danger"
          />
          {totals.refunded > 0 && (
            <StatCard
              label="Refunded (Cancelled/Returned)"
              value={formatCurrencyCompact(totals.refunded)}
              title={formatCurrency(totals.refunded)}
              icon={RotateCcw}
              tone="warning"
            />
          )}
          <StatCard
            label="Total Balance"
            value={formatCurrencyCompact(totals.balance)}
            title={formatCurrency(totals.balance)}
            icon={Wallet}
            tone="primary"
          />
        </div>
      )}

      <div className="card card-pad">
        <p className="lede-hint">
          Company &rsaquo; Bank &rsaquo; Payment Mode &mdash; click a row to expand into its own Cards. A "Floater"
          card (set under Master Data &gt; Payment Cards) shares a pool with every other floater card at the same
          Bank &mdash; a deposit against one can fund spend on another &mdash; while a non-floater card's deposit
          only ever covers its own spend. ICICI and INDUSIND currently have every card set to Floater, so their
          per-card table still shows Consumed/Refunded/Utilization, just without Inward or Remaining Bal columns -
          no single floater card has a deposit or balance of its own to show, only utilization.
        </p>
        {isLoading ? (
          <div className="table-empty">
            <span className="spinner" /> Loading&hellip;
          </div>
        ) : (
          <FundBalanceTree nodes={tree} />
        )}
      </div>
    </div>
  );
}

function currentMonthValue() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
}

function StatementTab() {
  const { hasRole } = useAuth();
  const [month, setMonth] = useState(currentMonthValue());
  const [orderSource, setOrderSource] = useState("");
  const [exporting, setExporting] = useState(false);

  const { data: tree, isLoading } = useQuery({
    queryKey: ["fund-statement", month, orderSource],
    queryFn: () => getFundStatement(orderSource ? { month, order_source: orderSource } : { month }),
  });

  async function handleExport() {
    setExporting(true);
    try {
      const { blob, filename } = await exportFundStatement(orderSource ? { month, order_source: orderSource } : { month });
      triggerDownload(blob, filename);
    } finally {
      setExporting(false);
    }
  }

  const totals = (tree || []).reduce(
    (acc, c) => ({
      opening: acc.opening + c.opening,
      inward: acc.inward + c.inward,
      consumed: acc.consumed + c.consumed,
      refunded: acc.refunded + (c.refunded || 0),
      closing: acc.closing + c.closing,
    }),
    { opening: 0, inward: 0, consumed: 0, refunded: 0, closing: 0 }
  );

  return (
    <div>
      <p className="text-muted" style={{ marginBottom: 12, maxWidth: 680 }}>
        Opening Balance for a month is always last month's Closing Balance - nothing to carry forward by hand.
        The very first month a Company/Bank/Card is used, add its starting balance once under the{" "}
        <b>Ledger</b> tab with "This is an Opening Balance" checked - every month after that looks after itself.
      </p>
      <div className="filter-bar">
        <div className="field">
          <label>Month</label>
          <input type="month" value={month} onChange={(e) => setMonth(e.target.value)} />
        </div>
        <div className="field">
          <label>Source</label>
          <select value={orderSource} onChange={(e) => setOrderSource(e.target.value)}>
            <option value="">All</option>
            <option value="Manual">Manual</option>
            <option value="Automation">Automation</option>
          </select>
          {orderSource && (
            <span className="hint">
              Opening/Deposited/Closing still show the full total - only Spent/Refunded are narrowed to {orderSource} orders.
            </span>
          )}
        </div>
        {hasRole(...CAN_EXPORT) && (
          <button className="btn" style={{ alignSelf: "flex-end" }} onClick={handleExport} disabled={exporting}>
            {exporting ? <span className="spinner" /> : <Download size={14} />} Download Report
          </button>
        )}
      </div>

      {!isLoading && tree && (
        <div className="stat-grid" style={{ marginBottom: 18 }}>
          <StatCard
            label="Opening Balance"
            value={formatCurrencyCompact(totals.opening)}
            title={formatCurrency(totals.opening)}
            icon={PiggyBank}
            tone="primary"
          />
          <StatCard
            label="Deposited This Month"
            value={formatCurrencyCompact(totals.inward)}
            title={formatCurrency(totals.inward)}
            icon={ArrowDownCircle}
            tone="success"
          />
          <StatCard
            label="Spent This Month"
            value={formatCurrencyCompact(totals.consumed)}
            title={formatCurrency(totals.consumed)}
            icon={ArrowUpCircle}
            tone="danger"
          />
          <StatCard
            label="Closing Balance"
            value={formatCurrencyCompact(totals.closing)}
            title={formatCurrency(totals.closing)}
            icon={Wallet}
            tone="primary"
          />
        </div>
      )}

      <div className="card card-pad">
        <p className="lede-hint">
          Company &rsaquo; Bank &rsaquo; Payment Mode &mdash; click a row to expand. Every bank except ICICI also
          expands into its own Cards, each carrying its own Opening/Closing (see the Balance Dashboard tab for why).
        </p>
        {isLoading ? (
          <div className="table-empty">
            <span className="spinner" /> Loading&hellip;
          </div>
        ) : (
          <FundStatementTree nodes={tree} />
        )}
      </div>
    </div>
  );
}

const TABS = [
  { key: "balance", label: "Balance Dashboard" },
  { key: "statement", label: "Monthly Statement" },
  { key: "ledger", label: "Ledger" },
  { key: "import", label: "Bulk Import" },
];

export function FundsPage() {
  const [tab, setTab] = useState("balance");

  return (
    <div className="page">
      <PageHeader
        title="Funds"
        description="Track money deposited into each company's bank accounts and see what ordering has drawn from each one."
      />

      <div style={{ display: "flex", gap: 8, marginBottom: 18 }}>
        {TABS.map((t) => (
          <button key={t.key} className={tab === t.key ? "btn btn-primary" : "btn"} onClick={() => setTab(t.key)}>
            {t.key === "balance" && <Landmark size={15} style={{ marginRight: 4, verticalAlign: -2 }} />}
            {t.key === "statement" && <CalendarClock size={15} style={{ marginRight: 4, verticalAlign: -2 }} />}
            {t.label}
          </button>
        ))}
      </div>

      {tab === "balance" && <BalanceTab />}
      {tab === "statement" && <StatementTab />}
      {tab === "ledger" && <LedgerTab />}
      {tab === "import" && <BulkImportTab />}
    </div>
  );
}
