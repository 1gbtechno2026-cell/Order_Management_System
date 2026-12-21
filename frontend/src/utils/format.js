export function formatCurrency(value) {
  const n = Number(value ?? 0);
  return n.toLocaleString("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });
}

const LAKH = 1_00_000;
const CRORE = 1_00_00_000;

/** Indian-style compact form for large stat-card figures: below 1 lakh shows the full
 * rupee amount, below 1 crore shows "X.XX L", at or above 1 crore shows "X.XX Cr". */
export function formatCurrencyCompact(value) {
  const n = Number(value ?? 0);
  const abs = Math.abs(n);
  const sign = n < 0 ? "-" : "";
  if (abs >= CRORE) return `${sign}₹${(abs / CRORE).toFixed(2)} Cr`;
  if (abs >= LAKH) return `${sign}₹${(abs / LAKH).toFixed(2)} L`;
  return formatCurrency(n);
}

export function formatNumber(value) {
  return Number(value ?? 0).toLocaleString("en-IN");
}

export function formatDate(value) {
  if (!value) return "-";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString("en-IN", { year: "numeric", month: "short", day: "numeric" });
}

export function formatDateTime(value) {
  if (!value) return "-";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString("en-IN", { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
