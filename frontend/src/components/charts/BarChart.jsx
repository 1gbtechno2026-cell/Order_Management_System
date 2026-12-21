import { Bar, BarChart as RBarChart, CartesianGrid, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartStatus } from "./ChartStatus";

function BarTooltip({ active, payload, label, valueFormatter, clickable }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip-row">
        <b>{label}</b>
      </div>
      {payload.map((p) => (
        <div className="chart-tooltip-value" key={p.dataKey}>
          <span className="chart-tooltip-dot" style={{ background: p.color }} />
          {p.name}: {valueFormatter ? valueFormatter(p.value) : p.value}
        </div>
      ))}
      {clickable && <div className="chart-tooltip-hint">Click for details</div>}
    </div>
  );
}

/**
 * Horizontal ranked bar chart - one bar per category (Orders by Brand, Top Products), each
 * cell colored from the fixed categorical palette so identity stays consistent across
 * re-renders/filters. `data` is [{label, value, color}]; height auto-scales with row count
 * unless `height` is given explicitly. `valueFormatter` is used on the axis, where space is
 * tight (so it's typically the compact "X.XX Cr" form); the tooltip defaults to that same
 * formatter but takes its own `tooltipValueFormatter` when the full, uncompressed figure
 * (e.g. the exact rupee amount) should be shown on hover instead. `onBarClick`, when given,
 * makes every bar clickable (cursor + a "click for details" hint) and is called with that
 * bar's own data point.
 */
export function BarChart({ data, valueFormatter, tooltipValueFormatter, onBarClick, isLoading, isError, emptyMessage, height }) {
  const isEmpty = !isLoading && !isError && (!data || data.length === 0);
  const chartHeight = height || Math.max(180, (data?.length || 0) * 34 + 24);

  const status = (
    <ChartStatus isLoading={isLoading} isError={isError} isEmpty={isEmpty} emptyMessage={emptyMessage} height={chartHeight} />
  );
  if (isLoading || isError || isEmpty) return status;

  return (
    <ResponsiveContainer width="100%" height={chartHeight}>
      <RBarChart data={data} layout="vertical" margin={{ top: 4, right: 56, bottom: 4, left: 4 }}>
        <CartesianGrid horizontal={false} stroke="var(--border)" />
        <XAxis
          type="number"
          domain={[0, (max) => max * 1.18]}
          tick={{ fontSize: 11, fill: "var(--text-faint)" }}
          tickFormatter={valueFormatter}
          axisLine={false}
          tickLine={false}
        />
        <YAxis
          type="category"
          dataKey="label"
          width={110}
          tick={{ fontSize: 12, fill: "var(--text)" }}
          axisLine={false}
          tickLine={false}
        />
        <Tooltip
          content={<BarTooltip valueFormatter={tooltipValueFormatter || valueFormatter} clickable={!!onBarClick} />}
          cursor={{ fill: "var(--surface-hover)" }}
        />
        <Bar
          dataKey="value"
          name="Value"
          radius={[0, 6, 6, 0]}
          maxBarSize={22}
          isAnimationActive
          onClick={onBarClick ? (entry) => onBarClick(entry) : undefined}
          style={onBarClick ? { cursor: "pointer" } : undefined}
        >
          {data.map((d) => (
            <Cell key={d.label} fill={d.color} />
          ))}
          {/* The rough/compact figure (e.g. "X.XX Cr") directly on the bar, so it's readable
              at a glance - the tooltip on hover still gives the exact full amount. */}
          <LabelList
            dataKey="value"
            position="right"
            formatter={valueFormatter}
            style={{ fontSize: 11, fill: "var(--text)" }}
          />
        </Bar>
      </RBarChart>
    </ResponsiveContainer>
  );
}
