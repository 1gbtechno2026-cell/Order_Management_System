export function StatusBadge({ active }) {
  return <span className={`badge ${active ? "badge-success" : "badge-neutral"}`}>{active ? "Active" : "Disabled"}</span>;
}

const ORDER_STATUS_TONE = {
  Placed: "info",
  Confirmed: "info",
  Delivered: "success",
  Cancelled: "danger",
  Returned: "warning",
};

export function OrderStatusBadge({ status }) {
  const tone = ORDER_STATUS_TONE[status] || "neutral";
  return <span className={`badge badge-${tone}`}>{status || "-"}</span>;
}

export function SourceBadge({ source }) {
  return <span className={`badge ${source === "Automation" ? "badge-info" : "badge-neutral"}`}>{source}</span>;
}
