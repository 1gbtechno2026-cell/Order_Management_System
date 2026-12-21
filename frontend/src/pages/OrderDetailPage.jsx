import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Trash2, ArrowLeft } from "lucide-react";
import { deleteOrder, getOrder } from "../services/orders";
import { PageHeader } from "../components/PageHeader";
import { OrderStatusBadge, SourceBadge } from "../components/Badge";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { useAuth } from "../hooks/useAuth";
import { formatCurrency, formatDate, formatDateTime, formatNumber } from "../utils/format";
import { CAN_DELETE_ORDERS, CAN_WRITE_ORDERS } from "../utils/roles";

function Item({ label, value }) {
  return (
    <div className="detail-item">
      <div className="label">{label}</div>
      <div className="value">{value ?? "-"}</div>
    </div>
  );
}

export function OrderDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { hasRole } = useAuth();
  const queryClient = useQueryClient();
  const [confirmDelete, setConfirmDelete] = useState(false);

  const { data: order, isLoading } = useQuery({ queryKey: ["order", id], queryFn: () => getOrder(id) });

  const deleteMutation = useMutation({
    mutationFn: () => deleteOrder(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["orders"] });
      navigate("/orders");
    },
  });

  if (isLoading || !order) {
    return (
      <div className="page">
        <span className="spinner" /> Loading&hellip;
      </div>
    );
  }

  return (
    <div className="page">
      <button className="btn btn-ghost btn-sm" style={{ marginBottom: 10 }} onClick={() => navigate("/orders")}>
        <ArrowLeft size={14} /> Back to Orders
      </button>

      <PageHeader title={`Order ${order.order_id}`} description={`Placed ${formatDate(order.order_date)} on ${order.platform_name}`}>
        {hasRole(...CAN_WRITE_ORDERS) && (
          <button className="btn" onClick={() => navigate(`/orders/${id}/edit`)}>
            <Pencil size={15} /> Edit
          </button>
        )}
        {hasRole(...CAN_DELETE_ORDERS) && (
          <button className="btn btn-danger" onClick={() => setConfirmDelete(true)}>
            <Trash2 size={15} /> Delete
          </button>
        )}
      </PageHeader>

      <div className="card card-pad" style={{ marginBottom: 16 }}>
        <div className="detail-grid">
          <Item label="Status" value={<OrderStatusBadge status={order.order_status_name} />} />
          <Item label="Source" value={<SourceBadge source={order.order_source} />} />
          <Item label="Customer Type" value={order.customer_type_name} />
          <Item label="Ordered By" value={order.ordered_by_name} />
        </div>
      </div>

      <div className="card card-pad" style={{ marginBottom: 16 }}>
        <h4 style={{ marginBottom: 14 }}>Product</h4>
        <div className="detail-grid">
          <Item label="Brand" value={order.brand_name} />
          <Item label="Model" value={order.model_name} />
          <Item label="Variant" value={order.variant_spec} />
          <Item label="Color" value={order.color} />
          <Item label="Quantity" value={formatNumber(order.quantity)} />
          <Item label="Unit Price" value={formatCurrency(order.unit_price)} />
          <Item label="Total Amount" value={formatCurrency(order.total_amount)} />
        </div>
      </div>

      <div className="card card-pad" style={{ marginBottom: 16 }}>
        <h4 style={{ marginBottom: 14 }}>Fulfillment &amp; Billing</h4>
        <div className="detail-grid">
          <Item label="Pincode" value={order.pincode} />
          <Item label="Payment Method" value={order.payment_method_id ? "On file" : "-"} />
          <Item label="Company" value={order.company_name} />
          <Item label="Bank" value={order.bank_name} />
          {/* One token per physical unit - an order for several pieces can carry several of
              each, filled in by the order import and/or accumulated by later Flyer/Tracking
              Update uploads (see excel_flyer_import.py::confirm_flyer_import). */}
          <Item label="Tracking ID(s)" value={order.shipment_refs} />
          <Item label="Invoice No(s)" value={order.invoice_refs} />
          <Item label="Remarks" value={order.remarks} />
        </div>
      </div>

      <div className="card card-pad">
        <h4 style={{ marginBottom: 14 }}>Record History</h4>
        <div className="detail-grid">
          <Item label="Created At" value={formatDateTime(order.created_at)} />
          <Item label="Last Updated" value={formatDateTime(order.updated_at)} />
        </div>
      </div>

      {confirmDelete && (
        <ConfirmDialog
          title="Delete order"
          message={`Permanently delete order ${order.order_id}? This cannot be undone.`}
          confirmLabel="Delete"
          danger
          busy={deleteMutation.isPending}
          onCancel={() => setConfirmDelete(false)}
          onConfirm={() => deleteMutation.mutate()}
        />
      )}
    </div>
  );
}
