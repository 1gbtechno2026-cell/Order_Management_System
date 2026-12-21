import { AlertTriangle, BarChart3 } from "lucide-react";

/** Compact inline status for a chart's data - never a large empty box. Returns null when
 * the chart should render normally (data present, not loading, no error). */
export function ChartStatus({ isLoading, isError, isEmpty, emptyMessage, height = 220 }) {
  if (!isLoading && !isError && !isEmpty) return null;
  return (
    <div className="chart-status" style={{ height }}>
      {isLoading ? (
        <span className="spinner" />
      ) : isError ? (
        <>
          <AlertTriangle size={18} />
          <span>Couldn't load this data.</span>
        </>
      ) : (
        <>
          <BarChart3 size={18} />
          <span>{emptyMessage || "No data for this range."}</span>
        </>
      )}
    </div>
  );
}
