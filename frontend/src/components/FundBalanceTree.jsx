import { useState } from "react";
import { ChevronRight } from "lucide-react";
import { HoverTip } from "./HoverTip";
import { DataTable } from "./DataTable";
import { formatCurrency, formatCurrencyCompact } from "../utils/format";

// Once a Payment Mode (or, for ICICI, a Bank) node is expanded down to its Cards, show
// them as a flat table rather than more collapsible rows - at that depth there's nothing
// left to drill into, and a table of cards side by side is easier to scan/compare than a
// repeated label. "Consumed" here is the gross figure (before refunds) - not stored
// separately, so it's derived as consumed + refunded; "Utilization After Refund" is the
// existing net consumed figure, and "Remaining Bal" is the existing balance.
//
// The first column's header depends on the payment mode it's under: only the "Card" mode
// actually identifies a physical card - every other mode (ONI, RTGS, Other, ...) that
// tags a PaymentCard row is using it to stand in for a login/account identity instead (see
// InwardFund.card_id's docstring), so the column reads "User Name" there instead of "Card".
function buildCardTableColumns(entityLabel, isPooled) {
  const columns = [{ key: "label", header: entityLabel }];
  // A floater card's own "Inward" and "balance" are both always 0 by construction (see
  // fund_balance_breakdown) - deposits aren't tracked per card in a pool, so either column
  // would just be a column of zeroes there. Consumed/Refunded/Utilization are still real
  // per-card data (every order still records exactly which card it was paid on) and always
  // stay - only these two are dropped for a pooled bank's table.
  if (!isPooled) {
    columns.push({ key: "inward", header: "Inward", align: "right", render: (c) => formatCurrency(c.inward) });
  }
  columns.push(
    { key: "gross_consumed", header: "Consumed", align: "right", render: (c) => formatCurrency(c.consumed + c.refunded) },
    { key: "refunded", header: "Refunded (Cancelled)", align: "right", render: (c) => formatCurrency(c.refunded) },
    { key: "net_consumed", header: "Utilization After Refund", align: "right", render: (c) => formatCurrency(c.consumed) }
  );
  if (!isPooled) {
    columns.push({
      key: "balance",
      header: "Remaining Bal",
      align: "right",
      render: (c) => <b style={c.balance < 0 ? { color: "var(--danger)" } : undefined}>{formatCurrency(c.balance)}</b>,
    });
  }
  return columns;
}

/** A balance never carries color on its own (dataviz rule: status is separate from
 * magnitude) - overspent/low/healthy is a distinct semantic signal shown as a labeled
 * badge, not inferred from the number's color alone. */
function balanceStatus(node) {
  if (node.balance < 0) return { tone: "danger", label: "Overspent" };
  if (node.inward > 0 && node.balance / node.inward < 0.1) return { tone: "warning", label: "Low" };
  return { tone: "success", label: "Healthy" };
}

/**
 * Collapsible Company > Bank > Payment Mode balance tree. Each row shows the three
 * figures a treasury view needs side by side (deposited / spent / remaining) rather than
 * a single magnitude bar, since here all three numbers matter, not just relative rank.
 */
// Banks where every card draws from one shared, fungible pool (see PaymentCard.is_floater) -
// a card's own Inward/Remaining Bal there are always 0 by construction (deposits aren't
// tracked per card in a pool), so those two columns are dropped from these two banks' card
// tables - Consumed/Refunded/Utilization still show normally, since those are real per-card.
const POOLED_BANKS = new Set(["ICICI", "INDUSIND"]);

export function FundBalanceTree({ nodes, depth = 0, bankLabel }) {
  if (!nodes || nodes.length === 0) {
    return depth === 0 ? (
      <p className="text-muted" style={{ fontSize: 13, padding: "8px 0" }}>
        No fund entries yet — add one under the Ledger tab or bulk-import a file.
      </p>
    ) : null;
  }
  return (
    <div className="breakdown-tree fund-tree" style={depth > 0 ? { marginLeft: 22 } : undefined}>
      {nodes.map((node, i) => (
        <FundRow key={node.label + i} node={node} depth={depth} bankLabel={bankLabel} />
      ))}
    </div>
  );
}

function FundRow({ node, depth, bankLabel }) {
  const [open, setOpen] = useState(depth === 0);
  const hasChildren = node.children && node.children.length > 0;
  const isCardTable = hasChildren && node.children.every((c) => "card_id" in c);
  // "No Card Recorded" / "No User Name Recorded" (card_id null) is a catch-all for money
  // tagged to this Bank/Company with no specific card - reconciled separately against a
  // bank-provided inward file rather than surfaced here, so it's dropped from the card
  // table itself. Still counted in every Bank/Payment Mode total above it (those sum the
  // raw cells, not this filtered list), so nothing here changes what the totals add up to.
  const cardTableRows = isCardTable ? node.children.filter((c) => c.card_id !== null) : node.children;
  const status = balanceStatus(node);

  // A Card leaf that never received its own deposit (every deposit for that bank/company
  // went through a different card, or "No Card Recorded") has Balance that's just -Spent -
  // no new information over Spent alone, so Deposited/Balance are dropped here and only
  // Utilization (Spent) shows, plus the status badge already carrying the sign. A card that
  // DOES have its own deposit (or the "No Card Recorded" bucket when it does) still shows
  // the full set, same as every Bank/Payment Mode heading always does.
  const isCardLeaf = "card_id" in node;
  const utilizationOnly = isCardLeaf && node.inward === 0;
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
                  tip={node.balance.toLocaleString("en-IN", { style: "currency", currency: "INR" })}
                  label="Exact Amount"
                >
                  <b>{formatCurrencyCompact(node.balance)}</b>
                </HoverTip>
                <label>Remaining Bal</label>
              </span>
            )}
          </span>
        </span>
      </button>
      {hasChildren && open && (
        isCardTable ? (
          <div style={{ marginLeft: 22, marginBottom: 8 }}>
            <DataTable
              columns={buildCardTableColumns(
                node.label === "Card" ? "Card" : "User Name",
                // A bank only counts as pooled here if EVERY shown row actually has nothing
                // to show in Inward/Balance - true for a real floater card by construction.
                POOLED_BANKS.has(bankLabel) && cardTableRows.every((c) => c.inward === 0 && c.balance === 0)
              )}
              rows={cardTableRows}
              rowKey="label"
            />
          </div>
        ) : (
          <FundBalanceTree nodes={node.children} depth={depth + 1} bankLabel={depth === 1 ? node.label : bankLabel} />
        )
      )}
    </div>
  );
}
