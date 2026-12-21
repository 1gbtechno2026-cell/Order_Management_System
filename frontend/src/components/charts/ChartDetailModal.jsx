import { useQuery } from "@tanstack/react-query";
import { Boxes, IndianRupee, ShoppingCart } from "lucide-react";
import { Modal } from "../Modal";
import { KPICard } from "./KPICard";
import { DrillDownTable } from "./DrillDownTable";
import { getDashboardStats } from "../../services/orders";
import { getProductBreakdown } from "../../services/analytics";
import { formatCurrency, formatNumber } from "../../utils/format";

/**
 * The popup a chart click opens - clicking a donut slice or a bar (Orders by Platform,
 * Orders by Status, Orders by Brand, Platform Performance, Top Products) shows this instead
 * of just navigating away or silently re-filtering the whole page. `filters` is the
 * Dashboard's own current filter set with the clicked dimension added on top (e.g. clicking
 * "Flipkart" passes {...filters, platform_id: 1}) - so a date range or other filter already
 * set on the page stays honored, and this popup never has to re-fetch or duplicate that
 * logic. It never changes the Dashboard's own filters - closing it returns to exactly what
 * was there before.
 */
export function ChartDetailModal({ title, filters, onClose }) {
  const { data: stats, isLoading: statsLoading } = useQuery({
    queryKey: ["chart-detail-stats", filters],
    queryFn: () => getDashboardStats(filters),
  });
  const { data: products, isLoading: productsLoading, isError: productsError } = useQuery({
    queryKey: ["chart-detail-products", filters],
    queryFn: () => getProductBreakdown(filters),
  });

  return (
    <Modal title={title} onClose={onClose} width="760px">
      <div className="stat-grid" style={{ marginBottom: 18 }}>
        <KPICard
          label="Orders"
          value={statsLoading ? "…" : formatNumber(stats?.total_orders)}
          icon={ShoppingCart}
          tone="primary"
          size="sm"
        />
        <KPICard
          label="Quantity"
          value={statsLoading ? "…" : formatNumber(stats?.total_quantity)}
          icon={Boxes}
          tone="info"
          size="sm"
        />
        <KPICard
          label="Order Value"
          value={statsLoading ? "…" : formatCurrency(stats?.total_order_value)}
          icon={IndianRupee}
          tone="hero"
          size="sm"
        />
      </div>

      <p className="lede-hint">Products within this scope, ranked by value - click a row to expand.</p>
      <div style={{ maxHeight: 380, overflowY: "auto" }}>
        <DrillDownTable
          nodes={products}
          isLoading={productsLoading}
          isError={productsError}
          emptyMessage="No orders in this scope."
        />
      </div>
    </Modal>
  );
}
