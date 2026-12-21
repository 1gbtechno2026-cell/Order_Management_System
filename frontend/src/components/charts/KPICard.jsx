import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { HoverTip } from "../HoverTip";

/**
 * KPI tile - icon chip, label, big primary number, and an optional comparison pill (only
 * rendered when the caller actually has a delta to show - never a fabricated "0%" for
 * metrics with no prior-period baseline; see DashboardPage's real period-over-period query).
 *
 * `size` drives the visual hierarchy across a bento layout: "hero" for the one metric that
 * matters most (bigger number, gradient surface), "md" (default) for the next tier, "sm"
 * for a compact inline tile when several secondary metrics are grouped in a row.
 */
export function KPICard({ label, value, title, icon: Icon, tone = "primary", size = "md", deltaPct, deltaLabel, metrics }) {
  const hasDelta = typeof deltaPct === "number" && Number.isFinite(deltaPct);
  const isUp = hasDelta && deltaPct >= 0;
  const iconSize = size === "hero" ? 20 : size === "sm" || size === "combo" ? 15 : 17;

  const delta = hasDelta && (
    <div className={`kpi-delta ${isUp ? "kpi-delta-up" : "kpi-delta-down"}`}>
      {isUp ? <ArrowUpRight size={13} /> : <ArrowDownRight size={13} />}
      {Math.abs(deltaPct).toFixed(1)}%{deltaLabel ? <span className="kpi-delta-label"> {deltaLabel}</span> : null}
    </div>
  );

  // A single card carrying two related numbers (e.g. B2B Quantity + Amount) rather than
  // splitting them into two separate tiles that always have to be read side by side anyway.
  if (size === "combo") {
    return (
      <div className={`kpi-card kpi-card-combo kpi-card-${tone}`}>
        {Icon && (
          <div className="stat-icon">
            <Icon size={iconSize} />
          </div>
        )}
        <div className="kpi-combo-text">
          <div className="stat-label">{label}</div>
          <div className="kpi-combo-metrics">
            {metrics.map((m) => (
              <div key={m.label} className="kpi-combo-metric">
                <div className="kpi-combo-metric-label">{m.label}</div>
                <HoverTip tip={m.title} label="Exact Amount">
                  <div className="kpi-combo-metric-value">{m.value}</div>
                </HoverTip>
              </div>
            ))}
          </div>
        </div>
      </div>
    );
  }

  if (size === "sm") {
    return (
      <div className={`kpi-card kpi-card-sm kpi-card-${tone}`}>
        {Icon && (
          <div className="stat-icon">
            <Icon size={iconSize} />
          </div>
        )}
        <div className="kpi-sm-text">
          <div className="stat-label">{label}</div>
          <HoverTip tip={title} label="Exact Amount">
            <div className="stat-value">{value}</div>
          </HoverTip>
        </div>
        {delta}
      </div>
    );
  }

  return (
    <div className={`kpi-card kpi-card-${size} kpi-card-${tone}`}>
      {Icon && (
        <div className="stat-icon">
          <Icon size={iconSize} />
        </div>
      )}
      <div className="stat-label">{label}</div>
      <HoverTip tip={title} label="Exact Amount">
        <div className="stat-value">{value}</div>
      </HoverTip>
      {delta}
    </div>
  );
}
