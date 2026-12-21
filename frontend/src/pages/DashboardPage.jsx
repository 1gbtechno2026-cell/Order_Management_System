import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Boxes,
  Building2,
  ChartPie,
  CreditCard,
  Download,
  IndianRupee,
  Package,
  PackageCheck,
  Pencil,
  Store,
  TrendingUp,
  UserCog,
  Users2,
  Zap,
} from "lucide-react";
import { getDashboardStats } from "../services/orders";
import {
  exportCardBreakdown,
  getCardBreakdown,
  getEmployeeBreakdown,
  getGstBreakdown,
  getMarketplaceComparison,
  getOrdersTrend,
  getProductBreakdown,
} from "../services/analytics";
import { brands, orderStatuses, platforms } from "../services/resources";
import { triggerDownload } from "../services/api";
import { PageHeader } from "../components/PageHeader";
import { KPICard } from "../components/charts/KPICard";
import { DonutChart } from "../components/charts/DonutChart";
import { BarChart } from "../components/charts/BarChart";
import { LineChart } from "../components/charts/LineChart";
import { AnalyticsCard, ToggleGroup } from "../components/charts/AnalyticsCard";
import { FilterBar, EMPTY_FILTERS } from "../components/charts/FilterBar";
import { DrillDownTable } from "../components/charts/DrillDownTable";
import { ChartDetailModal } from "../components/charts/ChartDetailModal";
import { DashboardHeader } from "../components/charts/DashboardHeader";
import { useAuth } from "../hooks/useAuth";
import { CAN_EXPORT } from "../utils/roles";
import { categoryColor, statusColor } from "../utils/chartColors";
import { formatCurrency, formatCurrencyCompact, formatNumber } from "../utils/format";

// Three-tier hierarchy for the KPI bento: one hero metric (the number that actually
// drives decisions), two secondary metrics, and four compact tertiary ones - not all 7
// treated as equally important, since they aren't.
const KPI_HERO = { key: "total_order_value", label: "Total Order Value", icon: IndianRupee, tone: "hero", fmt: formatCurrencyCompact, full: formatCurrency };
const KPI_SECONDARY = [
  { key: "total_delivered_quantity", label: "Total Delivered Quantity", icon: PackageCheck, tone: "success", fmt: formatNumber },
  { key: "total_quantity", label: "Total Quantity", icon: Boxes, tone: "info", fmt: formatNumber },
];
const KPI_TERTIARY = [
  {
    key: "b2b", label: "B2B", icon: Building2, tone: "primary",
    metrics: [
      { key: "b2b_quantity", label: "Ordered", fmt: formatNumber },
      { key: "b2b_delivered_quantity", label: "Delivered", fmt: formatNumber },
      { key: "b2b_amount", label: "Amount", fmt: formatCurrencyCompact, full: formatCurrency },
    ],
  },
  {
    key: "b2c", label: "B2C", icon: Users2, tone: "info",
    metrics: [
      { key: "b2c_quantity", label: "Ordered", fmt: formatNumber },
      { key: "b2c_delivered_quantity", label: "Delivered", fmt: formatNumber },
      { key: "b2c_amount", label: "Amount", fmt: formatCurrencyCompact, full: formatCurrency },
    ],
  },
  { key: "manual_quantity", label: "Manual Order Quantity", icon: Pencil, tone: "warning", fmt: formatNumber },
  { key: "automation_quantity", label: "Automation Order Quantity", icon: Zap, tone: "success", fmt: formatNumber },
];

const TREND_METRICS = [
  { value: "revenue", label: "Revenue", color: "#6c5ce7" },
  { value: "order_count", label: "Orders", color: "#3d7fe0" },
  { value: "quantity", label: "Quantity", color: "#1e9e6a" },
];

const TABS = [
  { key: "products", label: "Products", icon: Package },
  { key: "gst", label: "GST & Pincode", icon: Building2 },
  { key: "cards", label: "Payment Cards", icon: CreditCard },
  { key: "employees", label: "Ordered By", icon: UserCog },
];

const BRAND_METRICS = [
  { value: "value", label: "Order Value" },
  { value: "quantity", label: "Quantity" },
];

const TOP_PRODUCT_METRICS = [
  { value: "revenue", label: "Revenue" },
  { value: "quantity", label: "Quantity" },
  { value: "orders", label: "Orders" },
];

const PLATFORM_METRICS = [
  { value: "order_count", label: "Orders" },
  { value: "quantity", label: "Quantity" },
  { value: "revenue", label: "Revenue" },
];

const DASHBOARD_QUERY_KEYS = [
  "dashboard-stats",
  "dashboard-stats-prev",
  "breakdown-products",
  "breakdown-gst",
  "breakdown-cards",
  "dashboard-trend",
  "dashboard-marketplace",
];

/** Same-length period immediately before [from, to], for a real (not fabricated) period-
 * over-period comparison on the KPI cards - only computed when both dates are explicit,
 * since "previous period" is undefined for an open-ended/all-time range. */
function previousPeriod(dateFrom, dateTo) {
  if (!dateFrom || !dateTo) return null;
  const from = new Date(dateFrom);
  const to = new Date(dateTo);
  const spanDays = Math.round((to - from) / 86400000) + 1;
  const prevTo = new Date(from);
  prevTo.setDate(prevTo.getDate() - 1);
  const prevFrom = new Date(prevTo);
  prevFrom.setDate(prevFrom.getDate() - spanDays + 1);
  const fmt = (d) => d.toISOString().slice(0, 10);
  return { date_from: fmt(prevFrom), date_to: fmt(prevTo) };
}

function pctDelta(curr, prev) {
  if (prev === undefined || prev === null || prev === 0) return undefined;
  return ((curr - prev) / prev) * 100;
}

const xFormatter = (d) => new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

export function DashboardPage() {
  const { hasRole } = useAuth();
  const queryClient = useQueryClient();
  const [filters, setFilters] = useState({ ...EMPTY_FILTERS });
  const [tab, setTab] = useState("products");
  const [trendMetric, setTrendMetric] = useState("revenue");
  const [brandMetric, setBrandMetric] = useState("value");
  const [topProductsMetric, setTopProductsMetric] = useState("revenue");
  const [platformMetric, setPlatformMetric] = useState("revenue");
  const [exporting, setExporting] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [activeStatuses, setActiveStatuses] = useState(null); // null until trend data tells us which exist
  // {title, filters} for the popup a chart click opens; null when closed. Shares the exact
  // queryKeys FilterBar's own lookups use, so this never triggers an extra network round trip.
  const [detail, setDetail] = useState(null);

  const { data: platformOpts } = useQuery({ queryKey: ["platforms-all"], queryFn: () => platforms.list({ page_size: 100, active_only: true }) });
  const { data: brandOpts } = useQuery({ queryKey: ["brands-all"], queryFn: () => brands.list({ page_size: 200, active_only: true }) });
  const { data: statusOpts } = useQuery({ queryKey: ["order-statuses-all"], queryFn: () => orderStatuses.list({ page_size: 50, active_only: true }) });
  const platformIdByName = useMemo(
    () => Object.fromEntries((platformOpts?.items || []).map((p) => [p.platform_name, p.platform_id])),
    [platformOpts]
  );
  const brandIdByName = useMemo(
    () => Object.fromEntries((brandOpts?.items || []).map((b) => [b.brand_name, b.brand_id])),
    [brandOpts]
  );
  const statusIdByName = useMemo(
    () => Object.fromEntries((statusOpts?.items || []).map((s) => [s.status_name, s.status_id])),
    [statusOpts]
  );

  function setFilter(key, value) {
    setFilters((prev) => ({ ...prev, [key]: value }));
  }
  function resetFilters() {
    setFilters({ ...EMPTY_FILTERS });
  }

  const prevRange = useMemo(() => previousPeriod(filters.date_from, filters.date_to), [filters.date_from, filters.date_to]);

  const { data: stats, isLoading: statsLoading, isError: statsError } = useQuery({
    queryKey: ["dashboard-stats", filters],
    queryFn: () => getDashboardStats(filters),
  });
  const { data: prevStats } = useQuery({
    queryKey: ["dashboard-stats-prev", filters, prevRange],
    queryFn: () => getDashboardStats({ ...filters, ...prevRange }),
    enabled: !!prevRange,
  });

  const { data: productTree, isLoading: productsLoading, isError: productsError } = useQuery({
    queryKey: ["breakdown-products", filters],
    queryFn: () => getProductBreakdown(filters),
  });
  const { data: gstTree, isLoading: gstLoading, isError: gstError } = useQuery({
    queryKey: ["breakdown-gst", filters],
    queryFn: () => getGstBreakdown(filters),
    enabled: tab === "gst",
  });
  const { data: cardRows, isLoading: cardsLoading, isError: cardsError } = useQuery({
    queryKey: ["breakdown-cards", filters],
    queryFn: () => getCardBreakdown(filters),
    enabled: tab === "cards",
  });
  const { data: employeeTree, isLoading: employeesLoading, isError: employeesError } = useQuery({
    queryKey: ["breakdown-employees", filters],
    queryFn: () => getEmployeeBreakdown(filters),
    enabled: tab === "employees",
  });
  const { data: trend, isLoading: trendLoading, isError: trendError } = useQuery({
    queryKey: ["dashboard-trend", filters],
    queryFn: () => getOrdersTrend(filters),
  });
  const { data: marketplace, isLoading: marketLoading, isError: marketError } = useQuery({
    queryKey: ["dashboard-marketplace", filters],
    queryFn: () => getMarketplaceComparison(filters),
  });

  // Quantity (units), not Order ID count - a multi-item order (one Order ID, two products)
  // should weigh in by how many units it actually placed, not count as a single order.
  const platformDonut = useMemo(
    () => (stats?.orders_by_platform || []).map((p, i) => ({ label: p.label, value: p.qty, color: categoryColor(i) })),
    [stats]
  );
  const statusDonut = useMemo(
    () => (stats?.orders_by_status || []).map((s, i) => ({ label: s.label, value: s.qty, color: statusColor(s.label, i) })),
    [stats]
  );
  const brandBars = useMemo(
    () =>
      (productTree || [])
        .slice()
        .sort((a, b) => (brandMetric === "quantity" ? b.quantity - a.quantity : b.total_amount - a.total_amount))
        .slice(0, 10)
        .map((b, i) => ({
          label: b.label,
          value: brandMetric === "quantity" ? b.quantity : b.total_amount,
          color: categoryColor(i),
        })),
    [productTree, brandMetric]
  );
  const topProductBars = useMemo(() => {
    const models = (productTree || []).flatMap((b) => b.children || []);
    const valueOf = (m) =>
      topProductsMetric === "quantity" ? m.quantity : topProductsMetric === "orders" ? m.order_count : m.total_amount;
    return models
      .slice()
      .sort((a, b) => valueOf(b) - valueOf(a))
      .slice(0, 10)
      .map((m, i) => ({ label: m.label, value: valueOf(m), color: categoryColor(i), model_id: m.model_id }));
  }, [productTree, topProductsMetric]);
  const platformBars = useMemo(
    () =>
      (marketplace || [])
        .slice()
        .sort((a, b) => b[platformMetric] - a[platformMetric])
        .map((p, i) => ({ label: p.platform, value: p[platformMetric], color: categoryColor(i) })),
    [marketplace, platformMetric]
  );

  // Each opens the same popup, scoped to whatever was clicked - see ChartDetailModal. The
  // Dashboard's own `filters` (date range, etc.) stay applied underneath; only the one
  // clicked dimension is added on top, and only for the popup, never onto the page itself.
  function openPlatformDetail(label) {
    const platform_id = platformIdByName[label];
    if (platform_id) setDetail({ title: `Platform: ${label}`, filters: { ...filters, platform_id } });
  }
  function openStatusDetail(label) {
    const order_status_id = statusIdByName[label];
    if (order_status_id) setDetail({ title: `Status: ${label}`, filters: { ...filters, order_status_id } });
  }
  function openBrandDetail(label) {
    const brand_id = brandIdByName[label];
    if (brand_id) setDetail({ title: `Brand: ${label}`, filters: { ...filters, brand_id } });
  }
  function openModelDetail(entry) {
    if (entry?.model_id) setDetail({ title: `Model: ${entry.label}`, filters: { ...filters, model_id: entry.model_id } });
  }

  const statusNames = useMemo(() => {
    const set = new Set();
    (trend || []).forEach((p) => Object.keys(p.status_counts || {}).forEach((s) => set.add(s)));
    return [...set];
  }, [trend]);
  const performanceSeries = useMemo(
    () => statusNames.map((s, i) => ({ key: s, label: s, color: statusColor(s, i) })),
    [statusNames]
  );
  const performanceData = useMemo(
    () =>
      (trend || []).map((p) => ({
        date: p.date,
        ...Object.fromEntries(statusNames.map((s) => [s, p.status_counts?.[s] || 0])),
      })),
    [trend, statusNames]
  );
  const effectiveActiveStatuses = activeStatuses ?? statusNames;

  async function handleRefresh() {
    setRefreshing(true);
    try {
      await queryClient.invalidateQueries({ predicate: (q) => DASHBOARD_QUERY_KEYS.includes(q.queryKey[0]) });
    } finally {
      setRefreshing(false);
    }
  }

  async function handleExportCards() {
    setExporting(true);
    try {
      const { blob, filename } = await exportCardBreakdown(filters);
      triggerDownload(blob, filename);
    } finally {
      setExporting(false);
    }
  }

  const trendValueFormatter = trendMetric === "revenue" ? formatCurrencyCompact : formatNumber;

  return (
    <div className="page">
      <PageHeader title="Dashboard" description="Ordering activity at a glance.">
        <DashboardHeader onRefresh={handleRefresh} refreshing={refreshing} />
      </PageHeader>

      <FilterBar filters={filters} onChange={setFilter} onReset={resetFilters} />

      <div className="kpi-bento-primary">
        <KPICard
          size="hero"
          label={KPI_HERO.label}
          value={statsLoading || stats?.[KPI_HERO.key] === undefined ? "—" : KPI_HERO.fmt(stats[KPI_HERO.key])}
          title={KPI_HERO.full ? KPI_HERO.full(stats?.[KPI_HERO.key]) : undefined}
          icon={KPI_HERO.icon}
          tone={KPI_HERO.tone}
          deltaPct={prevRange ? pctDelta(stats?.[KPI_HERO.key], prevStats?.[KPI_HERO.key]) : undefined}
          deltaLabel="vs prev. period"
        />
        {KPI_SECONDARY.map((def) => {
          const raw = stats?.[def.key];
          const prevRaw = prevStats?.[def.key];
          return (
            <KPICard
              key={def.key}
              size="md"
              label={def.label}
              value={statsLoading || raw === undefined ? "—" : def.fmt(raw)}
              icon={def.icon}
              tone={def.tone}
              deltaPct={prevRange ? pctDelta(raw, prevRaw) : undefined}
              deltaLabel="vs prev. period"
            />
          );
        })}
      </div>

      <div className="kpi-bento-secondary">
        {KPI_TERTIARY.map((def) => {
          if (def.metrics) {
            return (
              <KPICard
                key={def.key}
                size="combo"
                label={def.label}
                icon={def.icon}
                tone={def.tone}
                metrics={def.metrics.map((m) => {
                  const raw = stats?.[m.key];
                  return {
                    label: m.label,
                    value: statsLoading || raw === undefined ? "—" : m.fmt(raw),
                    title: m.full && raw !== undefined ? m.full(raw) : undefined,
                  };
                })}
              />
            );
          }
          const raw = stats?.[def.key];
          const prevRaw = prevStats?.[def.key];
          return (
            <KPICard
              key={def.key}
              size="sm"
              label={def.label}
              value={statsLoading || raw === undefined ? "—" : def.fmt(raw)}
              title={def.full && raw !== undefined ? def.full(raw) : undefined}
              icon={def.icon}
              tone={def.tone}
              deltaPct={prevRange ? pctDelta(raw, prevRaw) : undefined}
              deltaLabel="vs prev."
            />
          );
        })}
      </div>

      <div className="chart-grid chart-grid-3">
        <AnalyticsCard title="Orders by Platform" icon={ChartPie}>
          <DonutChart
            data={platformDonut}
            centerLabel="Units"
            unitLabel="units"
            onSliceClick={(entry) => openPlatformDetail(entry.label)}
            isLoading={statsLoading}
            isError={statsError}
          />
        </AnalyticsCard>
        <AnalyticsCard
          title="Orders by Brand"
          description="Top 10 brands"
          icon={TrendingUp}
          controls={<ToggleGroup options={BRAND_METRICS} active={brandMetric} onChange={setBrandMetric} />}
        >
          <BarChart
            data={brandBars}
            valueFormatter={brandMetric === "quantity" ? formatNumber : formatCurrencyCompact}
            tooltipValueFormatter={brandMetric === "quantity" ? formatNumber : formatCurrency}
            onBarClick={(entry) => openBrandDetail(entry.label)}
            isLoading={productsLoading}
            isError={productsError}
          />
        </AnalyticsCard>
        <AnalyticsCard title="Orders by Status" icon={Activity}>
          <DonutChart
            data={statusDonut}
            centerLabel="Units"
            unitLabel="units"
            onSliceClick={(entry) => openStatusDetail(entry.label)}
            isLoading={statsLoading}
            isError={statsError}
          />
        </AnalyticsCard>
      </div>

      <AnalyticsCard
        title="Revenue & Orders Analytics"
        description="Trend across the selected date range"
        icon={TrendingUp}
        fullWidth
        controls={<ToggleGroup options={TREND_METRICS} active={trendMetric} onChange={setTrendMetric} />}
      >
        <LineChart
          data={trend}
          series={TREND_METRICS.map((m) => ({ key: m.value, label: m.label, color: m.color }))}
          activeKeys={[trendMetric]}
          mode="area"
          height={300}
          xFormatter={xFormatter}
          valueFormatter={trendValueFormatter}
          tooltipValueFormatter={trendMetric === "revenue" ? formatCurrency : trendValueFormatter}
          isLoading={trendLoading}
          isError={trendError}
        />
      </AnalyticsCard>

      <AnalyticsCard
        title="Order Performance"
        description="Orders per status, over time - click a chip to toggle it"
        icon={Activity}
        fullWidth
        controls={
          performanceSeries.length > 0 && (
            <ToggleGroup options={performanceSeries.map((s) => ({ value: s.key, label: s.label, color: s.color, dot: true }))} active={effectiveActiveStatuses} onChange={setActiveStatuses} multi />
          )
        }
      >
        <LineChart
          data={performanceData}
          series={performanceSeries}
          activeKeys={effectiveActiveStatuses}
          mode="lines"
          height={300}
          xFormatter={xFormatter}
          valueFormatter={formatNumber}
          isLoading={trendLoading}
          isError={trendError}
          emptyMessage="No status data for this range."
        />
      </AnalyticsCard>

      <div className="chart-grid chart-grid-2">
        <AnalyticsCard
          title="Platform Performance"
          description="Amazon, Flipkart and every other platform, compared"
          icon={Store}
          fullWidth
          controls={<ToggleGroup options={PLATFORM_METRICS} active={platformMetric} onChange={setPlatformMetric} />}
        >
          <BarChart
            data={platformBars}
            valueFormatter={platformMetric === "revenue" ? formatCurrencyCompact : formatNumber}
            tooltipValueFormatter={platformMetric === "revenue" ? formatCurrency : formatNumber}
            onBarClick={(entry) => openPlatformDetail(entry.label)}
            isLoading={marketLoading}
            isError={marketError}
          />
        </AnalyticsCard>
        <AnalyticsCard
          title="Top Products"
          description="Top 10 models"
          icon={Package}
          fullWidth
          controls={<ToggleGroup options={TOP_PRODUCT_METRICS} active={topProductsMetric} onChange={setTopProductsMetric} />}
        >
          <BarChart
            data={topProductBars}
            valueFormatter={topProductsMetric === "revenue" ? formatCurrencyCompact : formatNumber}
            tooltipValueFormatter={topProductsMetric === "revenue" ? formatCurrency : formatNumber}
            onBarClick={openModelDetail}
            isLoading={productsLoading}
            isError={productsError}
          />
        </AnalyticsCard>
      </div>

      <AnalyticsCard
        title="Drill Down"
        icon={ChartPie}
        fullWidth
        controls={
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <div className="tab-bar" style={{ margin: 0, padding: 3 }}>
              {TABS.map((t) => (
                <button key={t.key} type="button" className={`tab-button${tab === t.key ? " active" : ""}`} onClick={() => setTab(t.key)}>
                  <t.icon size={14} style={{ verticalAlign: -2, marginRight: 5 }} />
                  {t.label}
                </button>
              ))}
            </div>
            {tab === "cards" && hasRole(...CAN_EXPORT) && (
              <button className="btn btn-sm" onClick={handleExportCards} disabled={exporting}>
                {exporting ? <span className="spinner" /> : <Download size={14} />} Export
              </button>
            )}
          </div>
        }
      >
        {tab === "products" && (
          <DrillDownTable nodes={productTree} isLoading={productsLoading} isError={productsError} emptyMessage="No products ordered in this range." />
        )}
        {tab === "gst" && (
          <DrillDownTable
            nodes={gstTree}
            isLoading={gstLoading}
            isError={gstError}
            emptyMessage="No GST party data for this range."
            meta={(node) =>
              node.gst_no || node.pincode || node.delivery_pincodes ? (
                <>
                  {node.gst_no && <span className="tree-chip">{node.gst_no}</span>}
                  {node.billing_code && <span className="tree-chip">{node.billing_code}</span>}
                  {node.pincode && <span className="tree-chip">PIN {node.pincode}</span>}
                  {/* Orders under this GST were actually delivered to a wider set of pincodes
                      than the party's own registered one - shown only when they differ. */}
                  {node.delivery_pincodes && (
                    <span className="tree-chip" title="Pincodes orders under this GST were actually delivered to">
                      Delivered to: {node.delivery_pincodes}
                    </span>
                  )}
                </>
              ) : null
            }
          />
        )}
        {tab === "cards" && (
          <DrillDownTable
            nodes={cardRows}
            isLoading={cardsLoading}
            isError={cardsError}
            emptyMessage="No card spend for this range."
            meta={(node) =>
              node.bank_name || node.company_name ? (
                <>
                  {node.card_type && (
                    <span className={`badge ${node.card_type === "Parent" ? "badge-info" : "badge-neutral"}`}>{node.card_type}</span>
                  )}
                  {node.bank_name && <span className="tree-chip">{node.bank_name}</span>}
                  {node.company_name && <span className="tree-chip">{node.company_name}</span>}
                </>
              ) : null
            }
          />
        )}
        {tab === "employees" && (
          <DrillDownTable
            nodes={employeeTree}
            isLoading={employeesLoading}
            isError={employeesError}
            emptyMessage="No orders in this range."
            meta={(node) =>
              // Only a drilled-in status row (a leaf - no children of its own) carries a
              // status color; the top-level Person row's own totals already sum every
              // status, so it gets no chip.
              node.children && node.children.length === 0 ? (
                <span className="tree-chip" style={{ color: statusColor(node.label), borderColor: statusColor(node.label) }}>
                  {node.label}
                </span>
              ) : null
            }
          />
        )}
      </AnalyticsCard>

      {detail && <ChartDetailModal title={detail.title} filters={detail.filters} onClose={() => setDetail(null)} />}
    </div>
  );
}
