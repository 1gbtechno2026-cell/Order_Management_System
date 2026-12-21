import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart as RLineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ChartStatus } from "./ChartStatus";

function TrendTooltip({ active, payload, label, series, valueFormatter, xFormatter }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip-row">
        <b>{xFormatter ? xFormatter(label) : label}</b>
      </div>
      {payload.map((p) => {
        const s = series.find((x) => x.key === p.dataKey);
        return (
          <div className="chart-tooltip-value" key={p.dataKey}>
            <span className="chart-tooltip-dot" style={{ background: p.color }} />
            {s?.label || p.dataKey}: {valueFormatter ? valueFormatter(p.value) : p.value}
          </div>
        );
      })}
    </div>
  );
}

/**
 * Shared line/area chart for time-series data. `series` is [{key, label, color}].
 * `mode="area"` renders a single filled area for the one active series (Revenue Trend's
 * metric switch); `mode="lines"` renders one thin line per active series simultaneously
 * (Order Performance's multi-select status toggle) - never both at once, since a filled
 * area under several overlapping series would just occlude itself. `valueFormatter` sets the
 * (typically compact) Y-axis labels; the tooltip uses that same formatter unless
 * `tooltipValueFormatter` gives it the full, uncompressed figure to show on hover instead.
 */
export function LineChart({
  data,
  series,
  activeKeys,
  xKey = "date",
  mode = "area",
  height = 300,
  xFormatter,
  valueFormatter,
  tooltipValueFormatter,
  isLoading,
  isError,
  emptyMessage,
}) {
  const isEmpty = !isLoading && !isError && (!data || data.length === 0);
  const status = (
    <ChartStatus isLoading={isLoading} isError={isError} isEmpty={isEmpty} emptyMessage={emptyMessage} height={height} />
  );
  if (isLoading || isError || isEmpty) return status;

  const active = series.filter((s) => activeKeys.includes(s.key));

  if (mode === "area") {
    const s = active[0] || series[0];
    return (
      <ResponsiveContainer width="100%" height={height}>
        <AreaChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <defs>
            <linearGradient id={`fill-${s.key}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={s.color} stopOpacity={0.32} />
              <stop offset="100%" stopColor={s.color} stopOpacity={0.02} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} stroke="var(--border)" />
          <XAxis dataKey={xKey} tickFormatter={xFormatter} tick={{ fontSize: 11, fill: "var(--text-faint)" }} axisLine={false} tickLine={false} minTickGap={24} />
          <YAxis tickFormatter={valueFormatter} tick={{ fontSize: 11, fill: "var(--text-faint)" }} axisLine={false} tickLine={false} width={56} />
          <Tooltip content={<TrendTooltip series={series} valueFormatter={tooltipValueFormatter || valueFormatter} xFormatter={xFormatter} />} />
          <Area
            type="monotone"
            dataKey={s.key}
            name={s.label}
            stroke={s.color}
            strokeWidth={2.5}
            fill={`url(#fill-${s.key})`}
            isAnimationActive
            animationDuration={500}
          />
        </AreaChart>
      </ResponsiveContainer>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={height}>
      <RLineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={false} stroke="var(--border)" />
        <XAxis dataKey={xKey} tickFormatter={xFormatter} tick={{ fontSize: 11, fill: "var(--text-faint)" }} axisLine={false} tickLine={false} minTickGap={24} />
        <YAxis tickFormatter={valueFormatter} tick={{ fontSize: 11, fill: "var(--text-faint)" }} axisLine={false} tickLine={false} width={40} />
        <Tooltip content={<TrendTooltip series={series} valueFormatter={tooltipValueFormatter || valueFormatter} xFormatter={xFormatter} />} />
        {active.map((s) => (
          <Line
            key={s.key}
            type="monotone"
            dataKey={s.key}
            name={s.label}
            stroke={s.color}
            strokeWidth={2.25}
            dot={false}
            activeDot={{ r: 4 }}
            isAnimationActive
            animationDuration={500}
          />
        ))}
      </RLineChart>
    </ResponsiveContainer>
  );
}
