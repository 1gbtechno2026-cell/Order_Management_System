import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createOrder, getOrder, updateOrder } from "../services/orders";
import {
  banks,
  billingParties,
  brands,
  companies,
  customerTypes,
  models,
  orderStatuses,
  paymentCards,
  paymentMethods,
  platformAccounts,
  platforms,
  users,
  variants,
} from "../services/resources";
import { PageHeader } from "../components/PageHeader";
import { SearchableSelect } from "../components/SearchableSelect";
import { formatCurrency } from "../utils/format";

const emptyForm = {
  order_id: "",
  platform_id: "",
  platform_account_id: "",
  brand_id: "",
  model_id: "",
  variant_id: "",
  customer_type_id: "",
  billing_party_id: "",
  payment_method_id: "",
  card_id: "",
  company_id: "",
  bank_id: "",
  order_status_id: "",
  ordered_by: "",
  quantity: 1,
  total_amount: "",
  pincode: "",
  order_date: new Date().toISOString().slice(0, 10),
  order_source: "Manual",
  remarks: "",
};

// These stay small, fixed enumerations (a handful to a few dozen rows), so a plain
// preloaded <select> is fine. Platform Accounts / Models / Variants / Billing Parties
// don't have that ceiling - see SearchableSelect.jsx - so they get the searchable
// dropdown instead, scoped to their parent (platform / brand / model) via filter_fields
// on the backend.
function useSmallOptions(resourceKey, resource) {
  return useQuery({ queryKey: [resourceKey, "options"], queryFn: () => resource.list({ page_size: 500, active_only: true }) });
}

export function OrderFormPage() {
  const { id } = useParams();
  const isEdit = !!id;
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [form, setForm] = useState(emptyForm);
  const [error, setError] = useState("");

  const { data: existing } = useQuery({
    queryKey: ["order", id],
    queryFn: () => getOrder(id),
    enabled: isEdit,
  });

  // Resolve the brand/model chain for an existing order via two targeted lookups,
  // rather than fetching every model/variant to search through client-side.
  const { data: existingVariant } = useQuery({
    queryKey: ["variants", "item", existing?.variant_id],
    queryFn: () => variants.get(existing.variant_id),
    enabled: !!existing?.variant_id,
  });
  const { data: existingModel } = useQuery({
    queryKey: ["models", "item", existingVariant?.model_id],
    queryFn: () => models.get(existingVariant.model_id),
    enabled: !!existingVariant?.model_id,
  });

  const { data: platformOpts } = useSmallOptions("platforms", platforms);
  const { data: brandOpts } = useSmallOptions("brands", brands);
  const { data: customerTypeOpts } = useSmallOptions("customer-types", customerTypes);
  const { data: paymentMethodOpts } = useSmallOptions("payment-methods", paymentMethods);
  const { data: statusOpts } = useSmallOptions("order-statuses", orderStatuses);
  const { data: userOpts } = useSmallOptions("users", users);
  const { data: companyOpts } = useSmallOptions("companies", companies);
  const { data: bankOpts } = useSmallOptions("banks", banks);

  const selectedMethodName = paymentMethodOpts?.items.find(
    (p) => String(p.payment_method_id) === String(form.payment_method_id)
  )?.method_name;
  const isCard = selectedMethodName?.toLowerCase() === "card";
  const isCod = selectedMethodName?.toLowerCase() === "cod";
  // A Card order's Company/Bank always come from the selected card server-side (see
  // _apply_fund_fields in app/routes/orders.py) - showing the fields here would just be
  // confusing since anything picked would be silently overridden. COD moves no company
  // funds at order time, so neither applies there either.
  const needsFundFields = !!selectedMethodName && !isCard && !isCod;

  useEffect(() => {
    if (existing && existingModel) {
      setForm({
        order_id: existing.order_id,
        platform_id: existing.platform_id,
        platform_account_id: existing.platform_account_id || "",
        brand_id: existingModel.brand_id,
        model_id: existingModel.model_id,
        variant_id: existing.variant_id,
        customer_type_id: existing.customer_type_id || "",
        billing_party_id: existing.billing_party_id || "",
        payment_method_id: existing.payment_method_id || "",
        card_id: existing.card_id || "",
        company_id: existing.company_id || "",
        bank_id: existing.bank_id || "",
        order_status_id: existing.order_status_id,
        ordered_by: existing.ordered_by,
        quantity: existing.quantity,
        total_amount: existing.total_amount,
        pincode: existing.pincode || "",
        order_date: existing.order_date,
        order_source: existing.order_source,
        remarks: existing.remarks || "",
      });
    }
  }, [existing, existingModel]);

  const quantityNum = Number(form.quantity) || 0;
  const unitPrice = quantityNum > 0 ? (Number(form.total_amount) || 0) / quantityNum : 0;

  function set(key, value) {
    setForm((prev) => {
      const next = { ...prev, [key]: value };
      if (key === "brand_id") {
        next.model_id = "";
        next.variant_id = "";
      }
      if (key === "model_id") next.variant_id = "";
      if (key === "platform_id") next.platform_account_id = "";
      return next;
    });
  }

  // Selecting a billing party fills in its stored pincode when the field is still empty -
  // an explicit Pincode the user has already typed is never overwritten.
  const { data: selectedBillingParty } = useQuery({
    queryKey: ["billing-parties", "item", form.billing_party_id],
    queryFn: () => billingParties.get(form.billing_party_id),
    enabled: !!form.billing_party_id,
  });
  useEffect(() => {
    if (selectedBillingParty?.pincode && !form.pincode) {
      setForm((prev) => ({ ...prev, pincode: selectedBillingParty.pincode }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedBillingParty]);

  const mutation = useMutation({
    mutationFn: (payload) => (isEdit ? updateOrder(id, payload) : createOrder(payload)),
    onSuccess: (order) => {
      queryClient.invalidateQueries({ queryKey: ["orders"] });
      navigate(`/orders/${order.ordering_id}`);
    },
    onError: (err) => setError(err.message),
  });

  function handleSubmit(e) {
    e.preventDefault();
    setError("");
    const payload = {
      order_id: form.order_id,
      platform_id: Number(form.platform_id),
      platform_account_id: form.platform_account_id ? Number(form.platform_account_id) : null,
      variant_id: Number(form.variant_id),
      customer_type_id: form.customer_type_id ? Number(form.customer_type_id) : null,
      billing_party_id: form.billing_party_id ? Number(form.billing_party_id) : null,
      payment_method_id: form.payment_method_id ? Number(form.payment_method_id) : null,
      card_id: form.card_id ? Number(form.card_id) : null,
      company_id: needsFundFields && form.company_id ? Number(form.company_id) : null,
      bank_id: needsFundFields && form.bank_id ? Number(form.bank_id) : null,
      order_status_id: form.order_status_id ? Number(form.order_status_id) : null,
      ordered_by: Number(form.ordered_by),
      quantity: Number(form.quantity),
      total_amount: Number(form.total_amount),
      pincode: form.pincode || null,
      order_date: form.order_date,
      order_source: form.order_source,
      remarks: form.remarks || null,
    };
    mutation.mutate(payload);
  }

  return (
    <div className="page">
      <PageHeader title={isEdit ? "Edit Order" : "Add Order"} description="Use the dropdowns for anything backed by master data — no free typing for platforms, products, or people." />

      {error && <div className="alert alert-danger">{error}</div>}

      <form onSubmit={handleSubmit} className="card card-pad" style={{ maxWidth: 900 }}>
        <div className="form-grid">
          <div className="field">
            <label>Order ID *</label>
            <input required value={form.order_id} onChange={(e) => set("order_id", e.target.value)} placeholder="e.g. ORD-10234" />
          </div>
          <div className="field">
            <label>Order Date *</label>
            <input type="date" required value={form.order_date} onChange={(e) => set("order_date", e.target.value)} />
          </div>

          <div className="field">
            <label>Platform *</label>
            <select required value={form.platform_id} onChange={(e) => set("platform_id", e.target.value)}>
              <option value="">Select...</option>
              {platformOpts?.items.map((p) => <option key={p.platform_id} value={p.platform_id}>{p.platform_name}</option>)}
            </select>
          </div>
          <div className="field">
            <label>Platform Account</label>
            <SearchableSelect
              value={form.platform_account_id || null}
              onChange={(v) => set("platform_account_id", v || "")}
              resource={platformAccounts}
              resourceKey="platform-accounts"
              valueKey="account_id"
              labelFn={(a) => a.label || a.account_identifier}
              extraParams={form.platform_id ? { platform_id: form.platform_id } : undefined}
              disabled={!form.platform_id}
              placeholder="Search account..."
            />
          </div>

          <div className="field">
            <label>Brand *</label>
            <select required value={form.brand_id} onChange={(e) => set("brand_id", e.target.value)}>
              <option value="">Select...</option>
              {brandOpts?.items.map((b) => <option key={b.brand_id} value={b.brand_id}>{b.brand_name}</option>)}
            </select>
          </div>
          <div className="field">
            <label>Model *</label>
            <SearchableSelect
              value={form.model_id || null}
              onChange={(v) => set("model_id", v || "")}
              resource={models}
              resourceKey="models"
              valueKey="model_id"
              labelFn={(m) => m.model_name}
              extraParams={form.brand_id ? { brand_id: form.brand_id } : undefined}
              disabled={!form.brand_id}
              required
              placeholder="Search model..."
            />
          </div>
          <div className="field">
            <label>Variant *</label>
            <SearchableSelect
              value={form.variant_id || null}
              onChange={(v) => set("variant_id", v || "")}
              resource={variants}
              resourceKey="variants"
              valueKey="variant_id"
              labelFn={(v) => `${v.variant_spec} / ${v.color}${v.sku ? ` · ${v.sku}` : ""}`}
              extraParams={form.model_id ? { model_id: form.model_id } : undefined}
              disabled={!form.model_id}
              required
              placeholder="Search variant..."
            />
          </div>

          <div className="field">
            <label>Customer Type</label>
            <select value={form.customer_type_id} onChange={(e) => set("customer_type_id", e.target.value)}>
              <option value="">None</option>
              {customerTypeOpts?.items.map((c) => <option key={c.customer_type_id} value={c.customer_type_id}>{c.customer_type}</option>)}
            </select>
          </div>
          <div className="field">
            <label>Ordered By *</label>
            <select required value={form.ordered_by} onChange={(e) => set("ordered_by", e.target.value)}>
              <option value="">Select employee...</option>
              {userOpts?.items.map((u) => <option key={u.user_id} value={u.user_id}>{u.name}</option>)}
            </select>
          </div>

          <div className="field">
            <label>Quantity *</label>
            <input type="number" min="1" required value={form.quantity} onChange={(e) => set("quantity", e.target.value)} />
          </div>
          <div className="field">
            <label>Total Amount *</label>
            <input type="number" min="0" step="0.01" required value={form.total_amount} onChange={(e) => set("total_amount", e.target.value)} />
          </div>
          <div className="field">
            <label>Unit Price</label>
            <input value={formatCurrency(unitPrice)} disabled />
          </div>

          <div className="field">
            <label>Pincode</label>
            <input value={form.pincode} onChange={(e) => set("pincode", e.target.value)} maxLength={10} />
            <span className="hint">Auto-fills from the GST/Billing Party once selected, if left blank.</span>
          </div>
          <div className="field">
            <label>GST / Billing Party</label>
            <SearchableSelect
              value={form.billing_party_id || null}
              onChange={(v) => set("billing_party_id", v || "")}
              resource={billingParties}
              resourceKey="billing-parties"
              valueKey="billing_party_id"
              labelFn={(b) => {
                const gst = b.gst_no ? `${b.gst_name} (${b.gst_no})` : b.gst_name;
                return b.billing_code ? `${gst} · ${b.billing_code}` : gst;
              }}
              placeholder="Search GST name, number, or code..."
            />
          </div>
          <div className="field">
            <label>Payment Method</label>
            <select value={form.payment_method_id} onChange={(e) => set("payment_method_id", e.target.value)}>
              <option value="">None</option>
              {paymentMethodOpts?.items.map((p) => <option key={p.payment_method_id} value={p.payment_method_id}>{p.method_name}</option>)}
            </select>
          </div>

          {isCard && (
            <div className="field">
              <label>Payment Card *</label>
              <SearchableSelect
                required
                value={form.card_id || null}
                onChange={(v) => set("card_id", v || "")}
                resource={paymentCards}
                resourceKey="payment-cards"
                valueKey="card_id"
                labelFn={(c) => c.card_label}
                placeholder="Search by last 5 digits or label..."
              />
              <span className="hint">Company and Bank are taken automatically from the selected card.</span>
            </div>
          )}
          {needsFundFields && (
            <>
              <div className="field">
                <label>Company *</label>
                <select required value={form.company_id} onChange={(e) => set("company_id", e.target.value)}>
                  <option value="">Select...</option>
                  {companyOpts?.items.map((c) => <option key={c.company_id} value={c.company_id}>{c.company_name}</option>)}
                </select>
                <span className="hint">Which of your own business entities paid for this order.</span>
              </div>
              <div className="field">
                <label>Bank *</label>
                <select required value={form.bank_id} onChange={(e) => set("bank_id", e.target.value)}>
                  <option value="">Select...</option>
                  {bankOpts?.items.map((b) => <option key={b.bank_id} value={b.bank_id}>{b.bank_name}</option>)}
                </select>
              </div>
            </>
          )}
          <div className="field">
            <label>Order Source *</label>
            <select required value={form.order_source} onChange={(e) => set("order_source", e.target.value)}>
              <option value="Manual">Manual</option>
              <option value="Automation">Automation</option>
            </select>
          </div>
          {isEdit && (
            <div className="field">
              <label>Order Status</label>
              <select value={form.order_status_id} onChange={(e) => set("order_status_id", e.target.value)}>
                {statusOpts?.items.map((s) => <option key={s.status_id} value={s.status_id}>{s.status_name}</option>)}
              </select>
            </div>
          )}

          <div className="field" style={{ gridColumn: "1 / -1" }}>
            <label>Remarks</label>
            <textarea rows={2} value={form.remarks} onChange={(e) => set("remarks", e.target.value)} />
          </div>
        </div>

        <div style={{ display: "flex", gap: 8, marginTop: 20 }}>
          <button type="submit" className="btn btn-primary" disabled={mutation.isPending}>
            {mutation.isPending ? <span className="spinner" /> : isEdit ? "Save Changes" : "Create Order"}
          </button>
          <button type="button" className="btn" onClick={() => navigate(-1)}>
            Cancel
          </button>
        </div>
      </form>
    </div>
  );
}
