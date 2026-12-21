import { useState } from "react";
import { ChevronRight } from "lucide-react";
import { ChartStatus } from "./ChartStatus";
import { formatCurrency, formatNumber } from "../../utils/format";

const DEPTH_WEIGHT = [700, 600, 500, 500];

function Row({ node, depth, meta }) {
  const [open, setOpen] = useState(depth === 0);
  const hasChildren = node.children && node.children.length > 0;

  return (
    <>
      <tr className={`dd-row${hasChildren ? " dd-row-clickable" : ""}`} onClick={() => hasChildren && setOpen((v) => !v)}>
        <td className="dd-label-cell">
          <span className="dd-indent" style={{ width: depth * 20 }} />
          <span className="dd-toggle">
            {hasChildren && <ChevronRight size={14} className={open ? "dd-chevron-open" : ""} />}
          </span>
          <span className="dd-label" style={{ fontWeight: DEPTH_WEIGHT[Math.min(depth, 3)] }}>
            {node.label}
          </span>
          {meta && <span className="dd-meta">{meta(node)}</span>}
        </td>
        <td className="dd-num">{formatNumber(node.quantity)}</td>
        <td className="dd-num">{formatNumber(node.order_count)}</td>
        <td className="dd-num dd-currency">{formatCurrency(node.total_amount)}</td>
      </tr>
      {hasChildren &&
        open &&
        node.children.map((child, i) => <Row key={child.label + i} node={child} depth={depth + 1} meta={meta} />)}
    </>
  );
}

/** BI-style expandable tree table - sticky header, row hover, expand/collapse, right-
 * aligned numeric columns with currency/quantity formatting. `nodes` is the same tree
 * shape the breakdown endpoints already return: [{label, quantity, order_count,
 * total_amount, children}]. `meta` optionally renders extra chips per row (GST no./
 * pincode on the GST tab). */
export function DrillDownTable({ nodes, meta, isLoading, isError, emptyMessage }) {
  const isEmpty = !isLoading && !isError && (!nodes || nodes.length === 0);
  if (isLoading || isError || isEmpty) {
    return <ChartStatus isLoading={isLoading} isError={isError} isEmpty={isEmpty} emptyMessage={emptyMessage} height={200} />;
  }

  return (
    <div className="dd-table-wrap">
      <table className="dd-table">
        <thead>
          <tr>
            <th>Name</th>
            <th className="dd-num">Quantity</th>
            <th className="dd-num">Orders</th>
            <th className="dd-num">Amount</th>
          </tr>
        </thead>
        <tbody>
          {nodes.map((node, i) => (
            <Row key={node.label + i} node={node} depth={0} meta={meta} />
          ))}
        </tbody>
      </table>
    </div>
  );
}
