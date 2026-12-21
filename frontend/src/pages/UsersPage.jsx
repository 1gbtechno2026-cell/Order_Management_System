import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Pencil, Ban, CheckCircle2 } from "lucide-react";
import { users } from "../services/resources";
import { PageHeader } from "../components/PageHeader";
import { DataTable } from "../components/DataTable";
import { Pagination } from "../components/Pagination";
import { FormModal } from "../components/FormModal";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { StatusBadge } from "../components/Badge";
import { useDebounce } from "../hooks/useDebounce";
import { ROLES } from "../utils/roles";

const ROLE_OPTIONS = Object.values(ROLES).map((r) => ({ value: r, label: r }));

export function UsersPage() {
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounce(search);
  const [editing, setEditing] = useState(null);
  const [disabling, setDisabling] = useState(null);
  const [formError, setFormError] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["users", page, debouncedSearch],
    queryFn: () => users.list({ page, page_size: 20, search: debouncedSearch || undefined }),
    placeholderData: keepPreviousData,
  });

  const createMutation = useMutation({
    mutationFn: (values) => users.create(values),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      setEditing(null);
      setFormError("");
    },
    onError: (err) => setFormError(err.message),
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, values }) => users.update(id, values),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      setEditing(null);
      setFormError("");
    },
    onError: (err) => setFormError(err.message),
  });

  const disableMutation = useMutation({
    mutationFn: (id) => users.remove(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      setDisabling(null);
    },
  });

  const items = data?.items || [];
  const isEdit = editing?.user_id;

  const fields = [
    { name: "name", label: "Name", required: true },
    { name: "email", label: "Email", type: "email", required: true },
    { name: "role", label: "Role", type: "select", required: true, options: ROLE_OPTIONS },
    {
      name: "password",
      label: isEdit ? "New Password" : "Password",
      type: "password",
      required: !isEdit,
      hint: isEdit ? "Leave blank to keep the current password." : undefined,
    },
  ];

  return (
    <div className="page">
      <PageHeader title="Users" description="Who can sign in, and what they're allowed to do.">
        <button className="btn btn-primary" onClick={() => setEditing({})}>
          <Plus size={15} /> Add User
        </button>
      </PageHeader>

      <div className="filter-bar">
        <div className="field" style={{ minWidth: 260 }}>
          <label>Search</label>
          <input value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Search name or email..." />
        </div>
      </div>

      <DataTable
        columns={[
          { key: "name", header: "Name" },
          { key: "email", header: "Email" },
          { key: "role", header: "Role" },
          { key: "status", header: "Status", render: (r) => <StatusBadge active={r.status} /> },
          {
            key: "actions",
            header: "",
            width: 90,
            render: (r) => (
              <div style={{ display: "flex", gap: 4 }}>
                <button className="icon-btn" title="Edit" onClick={() => setEditing(r)}>
                  <Pencil size={15} />
                </button>
                {r.status ? (
                  <button className="icon-btn" title="Disable" onClick={() => setDisabling(r)}>
                    <Ban size={15} />
                  </button>
                ) : (
                  <button className="icon-btn" title="Re-enable" onClick={() => updateMutation.mutate({ id: r.user_id, values: { status: true } })}>
                    <CheckCircle2 size={15} />
                  </button>
                )}
              </div>
            ),
          },
        ]}
        rows={items}
        rowKey="user_id"
        loading={isLoading}
      />

      {data && <Pagination page={data.page} pages={data.pages} total={data.total} pageSize={data.page_size} onPageChange={setPage} />}

      {editing && (
        <FormModal
          title={isEdit ? "Edit User" : "Add User"}
          fields={fields}
          initialValues={isEdit ? editing : { role: ROLES.VIEWER, status: true }}
          submitting={createMutation.isPending || updateMutation.isPending}
          error={formError}
          onClose={() => { setEditing(null); setFormError(""); }}
          onSubmit={(values) => {
            const payload = { ...values };
            if (isEdit && !payload.password) delete payload.password;
            if (isEdit) updateMutation.mutate({ id: editing.user_id, values: payload });
            else createMutation.mutate(payload);
          }}
        />
      )}

      {disabling && (
        <ConfirmDialog
          title="Disable user"
          message={`Disable ${disabling.name}? They won't be able to log in until re-enabled.`}
          confirmLabel="Disable"
          danger
          busy={disableMutation.isPending}
          onCancel={() => setDisabling(null)}
          onConfirm={() => disableMutation.mutate(disabling.user_id)}
        />
      )}
    </div>
  );
}
