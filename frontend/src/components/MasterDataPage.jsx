import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Pencil, Trash2, CheckCircle2 } from "lucide-react";
import { PageHeader } from "./PageHeader";
import { DataTable } from "./DataTable";
import { Pagination } from "./Pagination";
import { FormModal } from "./FormModal";
import { ConfirmDialog } from "./ConfirmDialog";
import { StatusBadge } from "./Badge";
import { useAuth } from "../hooks/useAuth";
import { useDebounce } from "../hooks/useDebounce";

/** "Companies" -> "Company", "Banks" -> "Bank" - a plain trailing-s strip alone turns
 * "Companies" into "Companie". */
function singularize(word) {
  if (/ies$/.test(word)) return word.replace(/ies$/, "y");
  return word.replace(/s$/, "");
}

/**
 * Renders a full add/edit/disable/search/paginate screen for one master table.
 * Every master-data page (Platforms, Brands, Models, ...) is this component with a
 * different `resourceKey`/`resource`/`columns`/`fields` config - see pages/master/*.jsx.
 */
export function MasterDataPage({
  resourceKey,
  resource,
  title,
  description,
  columns,
  fields,
  idField,
  searchPlaceholder,
  writeRoles,
  headerExtra,
  topContent,
  // Name of a field whose value may be a comma-separated list on CREATE only (e.g. Variants'
  // "color": "Black, White, Teal") - one record is created per listed value instead of one
  // record holding the literal joined string. A single value (no comma) behaves exactly as
  // before, so every other master-data page that doesn't pass this is unaffected.
  multiValueField,
}) {
  const { hasRole } = useAuth();
  const canWrite = hasRole(...writeRoles);
  const queryClient = useQueryClient();

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounce(search);
  const [editing, setEditing] = useState(null); // null = closed, {} = new, {...} = edit
  const [disabling, setDisabling] = useState(null);
  const [formError, setFormError] = useState("");
  const [lastResult, setLastResult] = useState(null); // {deleted, disabled, message} from the last delete attempt

  const { data, isLoading } = useQuery({
    queryKey: [resourceKey, page, debouncedSearch],
    queryFn: () => resource.list({ page, page_size: 20, search: debouncedSearch || undefined }),
    placeholderData: keepPreviousData,
  });

  const createMutation = useMutation({
    mutationFn: async (values) => {
      const rawMultiValue = multiValueField && values[multiValueField];
      const parts = rawMultiValue
        ? [...new Set(String(rawMultiValue).split(",").map((v) => v.trim()).filter(Boolean))]
        : [];
      if (parts.length <= 1) return resource.create(values);

      // One at a time, not Promise.all - a blank Code asks the backend to auto-generate a
      // unique one per row, and running these concurrently raced multiple requests through
      // that same generation logic at once, so two colors could compute the same SKU and
      // the second lost to a 409. Sequential costs a few hundred ms for a handful of colors
      // and sidesteps the race entirely - same end result as adding them one at a time by
      // hand, just from one submit.
      const created = [];
      for (let i = 0; i < parts.length; i++) {
        try {
          created.push(await resource.create({ ...values, [multiValueField]: parts[i] }));
        } catch (err) {
          if (i === 0) throw new Error(err.message || "Failed to add any of them.");
          throw new Error(
            `Added ${i} of ${parts.length} - stopped on "${parts[i]}": ${err.message || "an error"}. ` +
              "Already-added ones are saved; fix the rest and submit just those."
          );
        }
      }
      return created;
    },
    onSuccess: () => {
      setEditing(null);
      setFormError("");
    },
    onError: (err) => setFormError(err.message),
    // Unconditional (not just onSuccess) - a partial failure above still created some real
    // rows, and the table needs to reflect those even though the modal stays open on the error.
    onSettled: () => queryClient.invalidateQueries({ queryKey: [resourceKey] }),
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, values }) => resource.update(id, values),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [resourceKey] });
      setEditing(null);
      setFormError("");
    },
    onError: (err) => setFormError(err.message),
  });

  const disableMutation = useMutation({
    mutationFn: (id) => resource.remove(id),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: [resourceKey] });
      setDisabling(null);
      setLastResult(result);
    },
  });

  const items = data?.items || [];
  const allColumns = [
    ...columns,
    { key: "status", header: "Status", render: (row) => <StatusBadge active={row.status} /> },
  ];
  if (canWrite) {
    allColumns.push({
      key: "actions",
      header: "",
      width: 90,
      render: (row) => (
        <div style={{ display: "flex", gap: 4 }} onClick={(e) => e.stopPropagation()}>
          <button className="icon-btn" title="Edit" onClick={() => setEditing(row)}>
            <Pencil size={15} />
          </button>
          {row.status ? (
            <button
              className="icon-btn"
              title="Delete"
              onClick={() => {
                setLastResult(null);
                setDisabling(row);
              }}
            >
              <Trash2 size={15} />
            </button>
          ) : (
            <button
              className="icon-btn"
              title="Re-enable"
              onClick={() => updateMutation.mutate({ id: row[idField], values: { status: true } })}
            >
              <CheckCircle2 size={15} />
            </button>
          )}
        </div>
      ),
    });
  }

  return (
    <div className="page">
      <PageHeader title={title} description={description}>
        {headerExtra}
        {canWrite && (
          <button className="btn btn-primary" onClick={() => setEditing({})}>
            <Plus size={15} /> Add
          </button>
        )}
      </PageHeader>

      {lastResult && (
        <div className={`alert ${lastResult.deleted ? "alert-success" : "alert-info"}`}>{lastResult.message}</div>
      )}

      {topContent}

      <div className="filter-bar">
        <div className="field" style={{ minWidth: 260 }}>
          <label>Search</label>
          <input
            placeholder={searchPlaceholder || "Search..."}
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
        </div>
      </div>

      <DataTable columns={allColumns} rows={items} rowKey={idField} loading={isLoading} />

      {data && (
        <Pagination page={data.page} pages={data.pages} total={data.total} pageSize={data.page_size} onPageChange={setPage} />
      )}

      {editing && (
        <FormModal
          title={editing[idField] ? `Edit ${singularize(title)}` : `Add ${singularize(title)}`}
          fields={fields}
          initialValues={editing[idField] ? editing : { status: true }}
          submitting={createMutation.isPending || updateMutation.isPending}
          error={formError}
          onClose={() => {
            setEditing(null);
            setFormError("");
          }}
          onSubmit={(values) => {
            if (editing[idField]) updateMutation.mutate({ id: editing[idField], values });
            else createMutation.mutate(values);
          }}
        />
      )}

      {disabling && (
        <ConfirmDialog
          title="Delete record"
          message="Delete this record? If nothing else depends on it, it's removed for good. If it's already used elsewhere (an order, a variant, ...), it's disabled instead so that history stays intact - it'll stop appearing as an option for new orders, and can be re-enabled any time."
          confirmLabel="Delete"
          danger
          busy={disableMutation.isPending}
          onCancel={() => setDisabling(null)}
          onConfirm={() => disableMutation.mutate(disabling[idField])}
        />
      )}
    </div>
  );
}
