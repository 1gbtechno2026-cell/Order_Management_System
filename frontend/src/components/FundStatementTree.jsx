import { useState } from "react";
import { ChevronRight } from "lucide-react";
import { HoverTip } from "./HoverTip";
import { formatCurrencyCompact } from "../utils/format";

/** Same dataviz rule as FundBalanceTree - status is a separate, labeled signal, never
 * inferred from the closing figure's color alone. */
function closingStatus(node) {
  if (node.closing < 0) return { tone: "danger", label: "Overspent" };
  if (node.opening > 0 && node.closing / node.opening < 0.1) return { tone: "warning", label: "Low" };
  return { tone: "success", label: "Healthy" };
}

/**
 * Collapsible Company > Bank > Payment Mode (> Card) statement tree for one calendar month:
 * Opening Balance, that month's Inward/Consumed/Refunded, and the Closing Balance they
 * produce. Structurally the same idea as FundBalanceTree, with one more figure (Opening)
 * and "balance" renamed to "closing" - kept as its own component rather than a shared one
 * since the two are read differently: a live balance is one number, a statement is a
 * beginning-to-end story for a period.
 */
export function FundStatementTree({ nodes, depth = 0 }) {
  if (!nodes || nodes.length === 0) {
    return depth === 0 ? (
      <p className="text-muted" style={{ fontSize: 13, padding: "8px 0" }}>
        No fund activity for this month yet.
      </p>
    ) : null;
  }
  return (
    <div className="breakdown-tree fund-tree" style={depth > 0 ? { marginLeft: 22 } : undefined}>
      {nodes.map((node, i) => (
        <StatementRow key={node.label + i} node={node} depth={depth} />
      ))}
    </div>
  );
}

function StatementRow({ node, depth }) {
  const [open, setOpen] = useState(depth === 0);
  const hasChildren = node.children && node.children.length > 0;
  const status = closingStatus(node);

  // Same reasoning as FundBalanceTree: a Card leaf with no Opening carried in and no new
  // Inward this month has Closing that's just -Spent - no new information, so those three
  // figures collapse to a single Utilization figure plus the status badge.
  const isCardLeaf = "card_id" in node;
  const utilizationOnly = isCardLeaf && node.opening === 0 && node.inward === 0;
  // "After Refund" only means something once a refund actually happened - otherwise
  // there's nothing to net against and the label should just say "Utilization".
  const hasRefund = node.refunded > 0;

  return (
    <div className="tree-node">
      <button
        type="button"
        className={`tree-row fund-tree-row${hasChildren ? " tree-row-clickable" : ""}`}
        onClick={() => hasChildren && setOpen((v) => !v)}
        disabled={!hasChildren}
      >
        <span className="tree-row-content">
          <span className="tree-toggle">
            {hasChildren && <ChevronRight size={14} className={open ? "tree-chevron-open" : ""} />}
          </span>
          <span className="tree-label">{node.label}</span>
          <span className={`badge badge-${status.tone}`}>{status.label}</span>
          <span className="tree-spacer" />
          <span className="fund-figures">
            {!utilizationOnly && (
              <span className="fund-figure">
                <HoverTip tip={node.opening.toLocaleString("en-IN", { style: "currency", currency: "INR" })} label="Exact Amount">
                  <b>{formatCurrencyCompact(node.opening)}</b>
                </HoverTip>
                <label>Opening</label>
              </span>
            )}
            {!utilizationOnly && (
              <span className="fund-figure">
                <HoverTip tip={node.inward.toLocaleString("en-IN", { style: "currency", currency: "INR" })} label="Exact Amount">
                  <b>{formatCurrencyCompact(node.inward)}</b>
                </HoverTip>
                <label>Inward</label>
              </span>
            )}
            <span className="fund-figure">
              <HoverTip
                className={utilizationOnly ? "hover-tip-right" : undefined}
                tip={node.consumed.toLocaleString("en-IN", { style: "currency", currency: "INR" })}
                label="Exact Amount"
              >
                <b>{formatCurrencyCompact(node.consumed)}</b>
              </HoverTip>
              <label>{!hasRefund ? "Utilization" : "Utilization After Refund"}</label>
            </span>
            {node.refunded > 0 && (
              <span className="fund-figure">
                <HoverTip
                  className="hover-tip-right"
                  tip={node.refunded.toLocaleString("en-IN", { style: "currency", currency: "INR" })}
                  label="Exact Amount"
                >
                  <b>{formatCurrencyCompact(node.refunded)}</b>
                </HoverTip>
                <label>Refunded (Cancelled)</label>
              </span>
            )}
            {!utilizationOnly && (
              <span className={`fund-figure fund-figure-balance-${status.tone}`}>
                <HoverTip
                  className="hover-tip-right"
                  tip={node.closing.toLocaleString("en-IN", { style: "currency", currency: "INR" })}
                  label="Exact Amount"
                >
                  <b>{formatCurrencyCompact(node.closing)}</b>
                </HoverTip>
                <label>Closing</label>
              </span>
            )}
          </span>
        </span>
      </button>
      {hasChildren && open && <FundStatementTree nodes={node.children} depth={depth + 1} />}
    </div>
  );
}
