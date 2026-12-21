import { useState } from "react";
import { ChevronRight } from "lucide-react";
import { formatCurrencyCompact, formatNumber } from "../utils/format";

/**
 * A collapsible ranked list for drill-down breakdowns (Products: Brand > Model > Variant,
 * GST: Party > Model). Bar length encodes total_amount using one hue (a magnitude/ranking
 * job, not identity) - see the dataviz skill's color-formula: sequential data gets one hue,
 * never a color per row, which is what would make this a legend-needing categorical chart
 * instead of a simple ranked list.
 */
export function BreakdownTree({ nodes, depth = 0, meta }) {
  if (!nodes || nodes.length === 0) {
    return depth === 0 ? <p className="text-muted" style={{ fontSize: 13, padding: "8px 0" }}>No data for this range.</p> : null;
  }
  const max = Math.max(...nodes.map((n) => n.total_amount), 1);
  return (
    <div className="breakdown-tree" style={depth > 0 ? { marginLeft: 22 } : undefined}>
      {nodes.map((node, i) => (
        <TreeRow key={node.label + i} node={node} depth={depth} max={max} meta={meta} />
      ))}
    </div>
  );
}

function TreeRow({ node, depth, max, meta }) {
  const [open, setOpen] = useState(depth === 0);
  const hasChildren = node.children && node.children.length > 0;
  const barPct = Math.max(2, Math.round((node.total_amount / max) * 100));

  return (
    <div className="tree-node">
      <button
        type="button"
        className={`tree-row${hasChildren ? " tree-row-clickable" : ""}`}
        onClick={() => hasChildren && setOpen((v) => !v)}
        disabled={!hasChildren}
      >
        <span className="tree-bar" style={{ width: `${barPct}%` }} aria-hidden="true" />
        <span className="tree-row-content">
          <span className="tree-toggle">
            {hasChildren && <ChevronRight size={14} className={open ? "tree-chevron-open" : ""} />}
          </span>
          <span className="tree-label">{node.label}</span>
          {meta && meta(node)}
          <span className="tree-spacer" />
          <span className="tree-meta">
            {formatNumber(node.quantity)} units · {formatNumber(node.order_count)} orders
          </span>
          <span className="tree-amount">{formatCurrencyCompact(node.total_amount)}</span>
        </span>
      </button>
      {hasChildren && open && <BreakdownTree nodes={node.children} depth={depth + 1} />}
    </div>
  );
}
