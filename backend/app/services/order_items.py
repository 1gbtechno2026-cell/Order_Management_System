"""Line-item operations for the Header/Line-Item schema (orders / order_items /
order_item_shipments) - Phase 2. fund_balance_v2 is wired into a live, additive endpoint
(GET /api/funds/ledger); the others are not yet wired into any route. See
app/models/order_v2.py for why these tables exist without the rest of the app using them.
"""

from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.funds import Bank, Company, InwardFund
from app.models.lookups import OrderStatus
from app.models.order_v2 import Order, OrderItem
from app.services.analytics import REFUNDED_STATUSES


def _status_id(db: Session, status_name: str) -> int:
    status = db.query(OrderStatus).filter(OrderStatus.status_name == status_name).first()
    if status is None:
        raise ValueError(f"Order status '{status_name}' is not configured - run the seed script")
    return status.status_id


def cancel_partial_quantity(db: Session, order_item_id: int, cancel_quantity: int) -> OrderItem:
    """Splits an order_items line for a partial cancellation: the existing row keeps
    whatever quantity is still active, and a new row - same order_id/variant_id,
    linked back via parent_item_id - is created for the cancelled units at
    item_status_id = Cancelled. This is exactly what the UNIQUE(order_id, variant_id)
    constraint would normally forbid; migrate_partial_cancellation.sql narrowed that
    constraint to "root" lines only (parent_item_id IS NULL) specifically so a split
    child can coexist with its parent.

    Cancelling the item's *entire* remaining quantity just flips the existing row's
    status instead of creating a same-quantity, now-pointless split.

    Only undelivered units can be cancelled - delivered_quantity (maintained by the
    order_item_shipments trigger) is proof units have already shipped; a delivered unit
    the customer wants to send back is a Return, a different status and a different flow,
    not a cancellation.

    Owns its own transaction (commits on success, rolls back on any failure) - this is
    meant to be called as one complete, atomic operation.
    """
    if cancel_quantity <= 0:
        raise ValueError("cancel_quantity must be greater than 0")

    try:
        item = db.get(OrderItem, order_item_id)
        if item is None:
            raise ValueError(f"order_items.id={order_item_id} not found")

        cancellable = item.quantity - item.delivered_quantity
        if cancel_quantity > cancellable:
            raise ValueError(
                f"Cannot cancel {cancel_quantity} unit(s) - only {cancellable} of "
                f"{item.quantity} are still undelivered ({item.delivered_quantity} "
                f"already delivered on this line)"
            )

        cancelled_status_id = _status_id(db, "Cancelled")

        if cancel_quantity == item.quantity:
            # Full cancellation of this line - nothing to split.
            item.item_status_id = cancelled_status_id
        else:
            remaining_quantity = item.quantity - cancel_quantity
            item.quantity = remaining_quantity
            item.line_total = round(float(item.unit_price) * remaining_quantity, 2)
            db.flush()  # persist item.id for the split child's parent_item_id, and let
            # ck_order_items_delivered_within_ordered re-validate against the new quantity

            cancelled_line = OrderItem(
                order_id=item.order_id,
                variant_id=item.variant_id,
                quantity=cancel_quantity,
                unit_price=item.unit_price,
                line_total=round(float(item.unit_price) * cancel_quantity, 2),
                item_status_id=cancelled_status_id,
                parent_item_id=item.id,
            )
            db.add(cancelled_line)

        db.flush()

        # A split never changes what the order is really worth (5 units + 3 units is
        # still the same 8 units of money) - recomputed directly from the lines rather
        # than assumed unchanged, so the header stays correct even if it wasn't already.
        order = db.get(Order, item.order_id)
        order.total_amount = (
            db.query(func.coalesce(func.sum(OrderItem.line_total), 0))
            .filter(OrderItem.order_id == item.order_id)
            .scalar()
        )

        db.commit()
        db.refresh(item)
        return item
    except Exception:
        db.rollback()
        raise


def fund_balance_v2(db: Session, as_of_date: date | None = None) -> list[dict]:
    """Total Deposited / Spent / Balance per Company + Bank, computed against the new
    orders/order_items schema.

    Exposed as GET /api/funds/ledger - a new, additive endpoint. It does NOT replace
    /api/funds/balance, which still reads the old ordering_data table (see
    app/services/analytics.py::fund_balance_breakdown) and stays the one real users see
    until the order-creation/import write paths also move to orders/order_items - until
    then, this endpoint will correctly show 0 spend for every real order, since nothing
    writes to that schema yet.

    Spent explicitly excludes Cancelled/Returned/Refunded line items (REFUNDED_STATUSES) -
    that unit's payment came back to the business one way or another, so it must not count
    as money spent even though the header originally recorded the order against this
    company+bank.

    Grouped by Company + Bank only (two dimensions, not the three - Company + Bank +
    Payment Mode - the live Funds dashboard currently uses). If you want this to line up
    with that dashboard's granularity instead of being a coarser summary, add
    Order.payment_method_id to both queries' SELECT/GROUP BY.
    """
    excluded_status_ids = [_status_id(db, name) for name in REFUNDED_STATUSES]

    deposit_query = db.query(
        InwardFund.company_id, InwardFund.bank_id, func.sum(InwardFund.amount)
    )
    if as_of_date:
        deposit_query = deposit_query.filter(InwardFund.fund_date <= as_of_date)
    deposit_rows = deposit_query.group_by(InwardFund.company_id, InwardFund.bank_id).all()

    spend_query = (
        db.query(Order.company_id, Order.bank_id, func.sum(OrderItem.line_total))
        .join(OrderItem, OrderItem.order_id == Order.order_id)
        .filter(OrderItem.item_status_id.notin_(excluded_status_ids))
    )
    if as_of_date:
        spend_query = spend_query.filter(Order.order_date <= as_of_date)
    spend_rows = spend_query.group_by(Order.company_id, Order.bank_id).all()

    cells: dict[tuple[int | None, int | None], dict] = {}

    def _cell(company_id, bank_id) -> dict:
        key = (company_id, bank_id)
        cell = cells.get(key)
        if cell is None:
            cell = {"company_id": company_id, "bank_id": bank_id, "deposited": 0.0, "spent": 0.0}
            cells[key] = cell
        return cell

    for company_id, bank_id, amount in deposit_rows:
        _cell(company_id, bank_id)["deposited"] += float(amount or 0)
    for company_id, bank_id, amount in spend_rows:
        _cell(company_id, bank_id)["spent"] += float(amount or 0)

    company_names = {c.company_id: c.company_name for c in db.query(Company).all()}
    bank_names = {b.bank_id: b.bank_name for b in db.query(Bank).all()}

    result = []
    for cell in cells.values():
        cell["company_name"] = company_names.get(cell["company_id"])
        cell["bank_name"] = bank_names.get(cell["bank_id"])
        cell["balance"] = cell["deposited"] - cell["spent"]
        result.append(cell)
    result.sort(key=lambda c: -abs(c["balance"]))
    return result


def dashboard_stats_v2(db: Session) -> dict:
    """Total Orders / Total Order Value (Effective), computed against the new
    orders/order_items schema.

    NOT wired into the live GET /api/dashboard/stats - that endpoint powers the entire
    Dashboard page today and still reads the old ordering_data table. Swapping it to this
    query would be safe on its own (both schemas are currently empty), but the moment real
    orders start coming in through the current Order form / Excel import - which still
    write to ordering_data - the dashboard would silently show 0 for everything, since
    nothing populates orders/order_items yet. That's a write-path migration, a separate,
    larger task from this query. Exposed instead as GET /api/dashboard/stats-v2, additive,
    so it can be tested and compared without disturbing the live dashboard.

    Total Orders counts DISTINCT order_id - i.e. headers, not line items, so a multi-item
    order counts once no matter how many products it contains (the entire point of having
    a Header/Line-Item split in the first place).

    Total Order Value deliberately never reads orders.total_amount directly - that column
    reflects the order's original full value, not what still counts once REFUNDED_STATUSES
    lines are excluded. It's summed straight from order_items.line_total instead.
    """
    excluded_status_ids = [_status_id(db, name) for name in REFUNDED_STATUSES]

    total_orders = db.query(func.count(func.distinct(Order.order_id))).scalar() or 0

    total_order_value = (
        db.query(func.coalesce(func.sum(OrderItem.line_total), 0))
        .filter(OrderItem.item_status_id.notin_(excluded_status_ids))
        .scalar()
    )

    return {"total_orders": int(total_orders), "total_order_value": float(total_order_value or 0)}
