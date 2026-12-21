import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import { ChartStatus } from "./ChartStatus";
import { formatNumber } from "../../utils/format";

function DonutTooltip({ active, payload, total, unitLabel, clickable }) {
  if (!active || !payload?.length) return null;
  const p = payload[0];
  const pct = total > 0 ? ((p.value / total) * 100).toFixed(1) : "0.0";
  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip-row">
        <span className="chart-tooltip-dot" style={{ background: p.payload.color }} />
        <b>{p.name}</b>
      </div>
      <div className="chart-tooltip-value">
        {formatNumber(p.value)} {unitLabel} &middot; {pct}%
      </div>
      {clickable && <div className="chart-tooltip-hint">Click for details</div>}
    </div>
  );
}

/** Donut with the total in the center, a hover tooltip with %, and a legend - used for
 * Orders by Platform and Orders by Status. `data` is [{label, value, color}]. `onSliceClick`,
 * when given, makes every slice/legend entry clickable (cursor + a "click for details" hint
 * in the tooltip) and is called with the clicked slice's own data point. */
export function DonutChart({
  data, centerLabel = "Total", unitLabel = "orders", onSliceClick, isLoading, isError, emptyMessage, height = 260,
}) {
  const total = (data || []).reduce((sum, d) => sum + d.value, 0);
  const isEmpty = !isLoading && !isError && total === 0;

  const status = (
    <ChartStatus isLoading={isLoading} isError={isError} isEmpty={isEmpty} emptyMessage={emptyMessage} height={height} />
  );
  if (isLoading || isError || isEmpty) return status;

  return (
    <ResponsiveContainer width="100%" height={height}>
      <PieChart>
        <Pie
          data={data}
          dataKey="value"
          nameKey="label"
          cx="50%"
          cy="46%"
          innerRadius="74%"
          outerRadius="88%"
          paddingAngle={data.length > 1 ? 2.5 : 0}
          strokeWidth={0}
          isAnimationActive
          onClick={onSliceClick ? (entry) => onSliceClick(entry) : undefined}
          style={onSliceClick ? { cursor: "pointer" } : undefined}
        >
          {data.map((d) => (
            <Cell key={d.label} fill={d.color} />
          ))}
        </Pie>
        <text x="50%" y="44%" textAnchor="middle" dominantBaseline="middle" className="donut-center-value">
          {formatNumber(total)}
        </text>
        <text x="50%" y="44%" dy={20} textAnchor="middle" dominantBaseline="middle" className="donut-center-label">
          {centerLabel}
        </text>
        <Tooltip content={<DonutTooltip total={total} unitLabel={unitLabel} clickable={!!onSliceClick} />} />
        <Legend
          verticalAlign="bottom"
          height={40}
          iconType="circle"
          iconSize={8}
          formatter={(value) => <span className="donut-legend-label">{value}</span>}
        />
      </PieChart>
    </ResponsiveContainer>
  );
}
