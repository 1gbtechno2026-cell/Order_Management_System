import { useRef, useState } from "react";
import { FileDown, FileSpreadsheet, UploadCloud, X } from "lucide-react";
import { triggerDownload } from "../services/api";

function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** Drag-and-drop (or click-to-browse) Excel picker, used by every Import Excel tab. Fully
 * controlled - the parent owns the File in state, so clearing it after a successful confirm
 * is just `setFile(null)`, no ref-clearing needed. */
export function FileDropzone({ file, onFileChange, accept = ".xlsx,.xls", label = "Drag & drop your Excel file here" }) {
  const inputRef = useRef(null);
  const [dragOver, setDragOver] = useState(false);

  function pick(fileList) {
    const picked = fileList?.[0];
    if (picked) onFileChange(picked);
  }

  if (file) {
    return (
      <div className="dropzone dropzone-chosen">
        <div className="dropzone-icon">
          <FileSpreadsheet size={20} />
        </div>
        <div>
          <div className="dropzone-file-name">{file.name}</div>
          <div className="dropzone-file-meta">{formatBytes(file.size)} - ready to preview</div>
        </div>
        <button
          type="button"
          className="btn btn-sm dropzone-remove"
          onClick={(e) => {
            e.stopPropagation();
            onFileChange(null);
            if (inputRef.current) inputRef.current.value = "";
          }}
        >
          <X size={13} /> Remove
        </button>
      </div>
    );
  }

  return (
    <div
      className={`dropzone${dragOver ? " dropzone-active" : ""}`}
      onClick={() => inputRef.current?.click()}
      onDragOver={(e) => {
        e.preventDefault();
        setDragOver(true);
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragOver(false);
        pick(e.dataTransfer.files);
      }}
    >
      <div className="dropzone-icon">
        <UploadCloud size={20} />
      </div>
      <div className="dropzone-title">{label}</div>
      <div className="dropzone-hint">or click to browse - .xlsx / .xls</div>
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        hidden
        onChange={(e) => pick(e.target.files)}
      />
    </div>
  );
}

export function DownloadTemplateButton({ onDownload }) {
  const [busy, setBusy] = useState(false);
  async function handleClick() {
    setBusy(true);
    try {
      const { blob, filename } = await onDownload();
      triggerDownload(blob, filename);
    } finally {
      setBusy(false);
    }
  }
  return (
    <button type="button" className="btn btn-sm" onClick={handleClick} disabled={busy}>
      {busy ? <span className="spinner" /> : <FileDown size={14} />} Download Sample Template
    </button>
  );
}

export function SummaryStat({ label, value, tone, icon: Icon, note }) {
  return (
    <div className={`stat-card${tone ? ` stat-card-${tone}` : ""}`}>
      {Icon && (
        <div className="stat-icon">
          <Icon size={16} />
        </div>
      )}
      <div className="stat-label">{label}</div>
      <div className="stat-value" style={tone ? { color: `var(--${tone})` } : undefined}>
        {value}
      </div>
      {note && <div className="stat-note">{note}</div>}
    </div>
  );
}

/** idField/idLabel identify which column of the raw row to show as the "which row was
 * this" hint - "order_id" for orders, "account_identifier" for platform accounts, etc. */
export function ErrorTable({ rows, title, idField = "order_id", idLabel = "Order ID" }) {
  if (!rows || rows.length === 0) return null;
  return (
    <div className="card card-pad" style={{ marginTop: 16 }}>
      <h4 style={{ marginBottom: 10 }}>{title}</h4>
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th style={{ width: 70 }}>Row</th>
              <th>{idLabel}</th>
              <th>Problem</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.row_number}>
                <td>{r.row_number}</td>
                <td>{r.data?.[idField] || "-"}</td>
                <td className="text-danger">{r.errors.join("; ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
