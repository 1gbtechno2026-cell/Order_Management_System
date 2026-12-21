import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { UploadCloud } from "lucide-react";
import { MasterDataPage } from "../../components/MasterDataPage";
import { DownloadTemplateButton, ErrorTable, SummaryStat } from "../../components/ImportPreviewParts";
import { platformAccounts, platforms } from "../../services/resources";
import {
  confirmPlatformAccountImport,
  downloadPlatformAccountImportTemplate,
  previewPlatformAccountImport,
} from "../../services/platformAccountImport";
import { useAuth } from "../../hooks/useAuth";
import { CAN_WRITE_MASTER } from "../../utils/roles";

function ImportPanel({ onClose }) {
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
      setPreview(await previewPlatformAccountImport(file));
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
      const result = await confirmPlatformAccountImport(preview.import_token);
      setConfirmResult(result);
      setPreview(null);
      queryClient.invalidateQueries({ queryKey: ["platform-accounts"] });
      if (fileRef.current) fileRef.current.value = "";
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card card-pad" style={{ marginBottom: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
        <h4>Bulk Import Platform Accounts</h4>
        <button type="button" className="btn btn-sm" onClick={onClose}>
          Close
        </button>
      </div>
      <p className="text-muted" style={{ marginBottom: 12, maxWidth: 640, fontSize: 13 }}>
        For adding many accounts at once (e.g. thousands of platform logins) instead of one at a
        time. Every row is validated first — nothing is written until you confirm.
      </p>
      <div style={{ marginBottom: 14 }}>
        <DownloadTemplateButton onDownload={downloadPlatformAccountImportTemplate} />
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {confirmResult && <div className="alert alert-success">Imported {confirmResult.inserted} platform accounts.</div>}

      <form onSubmit={handlePreview} style={{ display: "flex", gap: 10, alignItems: "flex-end", marginBottom: 4 }}>
        <div className="field" style={{ flex: 1 }}>
          <label>Excel File *</label>
          <input ref={fileRef} type="file" accept=".xlsx,.xls" />
        </div>
        <button className="btn btn-primary" type="submit" disabled={busy}>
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
            {busy ? <span className="spinner" /> : `Confirm & Insert ${preview.valid_rows} Accounts`}
          </button>

          <ErrorTable rows={preview.errors} title="Rows with errors (not imported)" idField="account_identifier" idLabel="Account ID" />
          <ErrorTable rows={preview.duplicates} title="Duplicates (not imported)" idField="account_identifier" idLabel="Account ID" />
        </>
      )}
    </div>
  );
}

export function PlatformAccountsPage() {
  const { hasRole } = useAuth();
  const canWrite = hasRole(...CAN_WRITE_MASTER);
  const [importing, setImporting] = useState(false);

  const { data: platformOpts } = useQuery({ queryKey: ["platforms-all"], queryFn: () => platforms.list({ page_size: 200 }) });
  const platformName = (id) => platformOpts?.items.find((p) => p.platform_id === id)?.platform_name || `#${id}`;

  return (
    <MasterDataPage
      resourceKey="platform-accounts"
      resource={platformAccounts}
      title="Platform Accounts"
      description="Individual logins used per platform — the 'Platform ID' from your Excel sheets."
      idField="account_id"
      searchPlaceholder="Search platform, account ID, phone, email, or label..."
      writeRoles={CAN_WRITE_MASTER}
      headerExtra={
        canWrite && (
          <button type="button" className="btn" onClick={() => setImporting((v) => !v)}>
            <UploadCloud size={15} /> {importing ? "Hide Bulk Import" : "Bulk Import from Excel"}
          </button>
        )
      }
      topContent={importing && <ImportPanel onClose={() => setImporting(false)} />}
      columns={[
        { key: "platform_id", header: "Platform", render: (r) => platformName(r.platform_id) },
        { key: "account_identifier", header: "Account ID / Login" },
        { key: "phone_number", header: "Phone No." },
        { key: "parent_email", header: "Parent Email ID" },
        { key: "label", header: "Label" },
      ]}
      fields={[
        { name: "platform_id", label: "Platform", type: "select", required: true, optionsFrom: { resource: platforms, valueKey: "platform_id", labelKey: "platform_name" } },
        { name: "account_identifier", label: "Account ID / Login", required: true },
        { name: "phone_number", label: "Phone No." },
        { name: "parent_email", label: "Parent Email ID" },
        { name: "label", label: "Label", hint: "A friendly name, e.g. \"Amazon - Warehouse A\"" },
      ]}
    />
  );
}
