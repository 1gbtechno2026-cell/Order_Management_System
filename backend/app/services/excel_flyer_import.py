"""The courier/marketplace "flyer" upload - a post-order tracking export (Flipkart's E-Kart
flyer today; any courier's export tomorrow) that reports what happened to individual units
after the order was placed. Same validate-preview-confirm shape as the other imports.

Matching a flyer row back to one of our orders, in priority order:
  1. ORDER ID - when the flyer has this column (Flipkart's E-Kart export does) and it names
     exactly ONE of our orders, that's an unambiguous, direct match - no earlier setup needed.
     An Order ID that now spans more than one row (a multi-item order - see
     UniqueConstraint("order_id", "variant_id") on OrderingData) can't be resolved this way
     alone, since there's no way to tell which product line the flyer row is for; those fall
     through to Tracking ID / Invoice No like an Order-ID-less flyer would.
  2. Tracking ID / Invoice No - matched against the space-separated tokens stored in
     ordering_data.shipment_refs / invoice_refs (filled in by the order import - see
     excel_import.py's "shipmentid"/"invoices" column aliases). Only reached when Order ID
     didn't resolve the row - and the only path at all for a flyer format with no Order ID
     column, or for orders whose import never carried a Shipment ID/Invoice No.

An order for N pieces has N physical units, and in practice they almost never all arrive
delivered in the same flyer file; a normal pattern is "4 of this 8-piece order today, the
other 4 next week's file". So this doesn't just flip a Delivered/not switch - it records each
individual confirmed unit in order_delivery_unit (append-only, deduplicated on (ordering_id,
ref_token) so re-uploading the same file twice is a safe no-op), and derives the order's
Status from how many of its units have accumulated so far:
    0 confirmed            -> left alone (still whatever it was: Placed/Confirmed/ONP/...)
    0 < confirmed < qty    -> Partially Delivered
    confirmed >= qty       -> Delivered
Deliberately narrow about what counts as a delivery: only a flyer row whose Current Status
actually means "delivered" is ever recorded. Every other status word (Delivery_Update, RTO,
whatever a courier invents next) is left alone and reported as skipped rather than guessed -
see the Universal Ordering Format doc, open item 4.
"""

import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO

import pandas as pd
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.lookups import OrderStatus
from app.models.order_delivery import OrderDeliveryUnit
from app.models.ordering_data import OrderingData

FLYER_COLUMN_ALIASES = {
    "trackingid": "tracking_id_raw",
    "deliverytrackingid": "delivery_tracking_id_raw",
    "invoiceno": "invoice_no_raw",
    "invoicenumber": "invoice_no_raw",
    "currentstatus": "status_raw",
    "currentstatustime": "status_time_raw",
    "productquantity": "qty_raw",
    "merchantreferenceid": "reference_raw",
    "orderid": "order_id_raw",
}

# Every spelling actually seen so far that means the unit reached the customer. Anything not
# in this set is left untouched - see the module docstring.
DELIVERED_STATUS_WORDS = {"delivered"}

TERMINAL_STATUS_NAMES = ["Delivered", "Cancelled", "Returned", "Refunded"]


def _normalize_header(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h).strip().lower())


def _tokens(text: str | None) -> list[str]:
    if not text:
        return []
    return [t for t in re.split(r"[\s,]+", text.strip()) if t]


def _merge_tokens(existing: str | None, new_tokens: set[str]) -> str | None:
    """Adds `new_tokens` onto whatever's already in a space-separated refs field, without
    duplicating one that's already there - so confirming the same flyer twice, or a later
    flyer that reports a unit already seen, never writes the same Tracking ID/Invoice No in
    twice. Existing tokens keep their original order; genuinely new ones are appended."""
    current = set(_tokens(existing))
    truly_new = [t for t in sorted(new_tokens) if t not in current]
    if not truly_new:
        return existing
    return " ".join(_tokens(existing) + truly_new)


def _parse_date(value) -> "datetime.date | None":
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        return pd.to_datetime(value).date()
    except (ValueError, TypeError):
        return None


def _parse_unit_quantity(value) -> int:
    """How many physical units ONE flyer row's Tracking ID/Invoice No actually covers - NOT
    always 1. A shipment of several pieces of the same product can travel under a single
    Tracking ID and Invoice No (confirmed with the business: e.g. 15 units of one line item
    all sharing one invoice, a separate 5 units of another line sharing a different one), so
    treating every matched row as exactly one unit silently undercounts those. Falls back to
    1 - the old assumption - when the column is missing, blank, or not a usable number."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return 1
    try:
        qty = int(float(value))
    except (ValueError, TypeError):
        return 1
    return qty if qty > 0 else 1


def _build_token_index(db: Session) -> dict[str, list[int]]:
    """order_id -> the ordering_data row(s) whose shipment_refs/invoice_refs contain a given
    token. A token mapping to more than one order is a genuine ambiguity (duplicate tracking
    numbers shouldn't happen) - flagged, not silently resolved to either one."""
    index: dict[str, list[int]] = {}
    rows = (
        db.query(OrderingData.ordering_id, OrderingData.shipment_refs, OrderingData.invoice_refs)
        .filter((OrderingData.shipment_refs.isnot(None)) | (OrderingData.invoice_refs.isnot(None)))
        .all()
    )
    for ordering_id, shipment_refs, invoice_refs in rows:
        for tok in _tokens(shipment_refs) + _tokens(invoice_refs):
            index.setdefault(tok, []).append(ordering_id)
    return index


@dataclass
class PendingFlyerImport:
    units: list[dict]  # {ordering_id, order_id, ref_token, delivered_date}
    created_at: float = field(default_factory=time.time)


_PENDING_FLYER_IMPORTS: dict[str, PendingFlyerImport] = {}


def preview_flyer_import(db: Session, file_bytes: bytes) -> dict:
    df = pd.read_excel(BytesIO(file_bytes), dtype=object)
    df.columns = [FLYER_COLUMN_ALIASES.get(_normalize_header(c), _normalize_header(c)) for c in df.columns]
    rows = df.to_dict(orient="records")

    statuses = {s.status_name: s.status_id for s in db.query(OrderStatus).all()}
    for required in ("Delivered", "Partially Delivered"):
        if required not in statuses:
            raise ValueError(f"Order status '{required}' is not configured - run the seed script")
    terminal_ids = {statuses[n] for n in TERMINAL_STATUS_NAMES if n in statuses}

    # order_id -> [ordering_id, ...] - a list, not a single value, since one Order ID can now
    # span more than one row (a multi-item order). Most Order IDs still resolve to exactly one.
    order_rows = db.query(
        OrderingData.ordering_id, OrderingData.order_id, OrderingData.order_status_id, OrderingData.quantity
    ).all()
    by_ordering_id = {ordering_id: (oid, status_id, quantity) for ordering_id, oid, status_id, quantity in order_rows}
    ordering_ids_by_order_id: dict[str, list[int]] = {}
    for ordering_id, oid, _status_id, _quantity in order_rows:
        ordering_ids_by_order_id.setdefault(oid, []).append(ordering_id)
    token_index = _build_token_index(db)

    # Existing confirmed units per order, and the exact tokens already on file - both drive
    # idempotency (a token already recorded is never re-counted) and the running total used
    # to decide Partially Delivered vs Delivered. existing_counts is a QUANTITY total, not a
    # row count - one token can itself cover more than one physical unit (see
    # _parse_unit_quantity).
    existing_tokens: dict[int, set[str]] = {}
    existing_counts: dict[int, int] = {}
    for ordering_id, ref_token, unit_qty in db.query(
        OrderDeliveryUnit.ordering_id, OrderDeliveryUnit.ref_token, OrderDeliveryUnit.quantity
    ).all():
        existing_tokens.setdefault(ordering_id, set()).add(ref_token)
        existing_counts[ordering_id] = existing_counts.get(ordering_id, 0) + unit_qty

    to_record: list[dict] = []
    staged_tokens: dict[int, set[str]] = {}  # this file's own new tokens per order, for within-file dedup
    staged_quantities: dict[int, int] = {}  # this file's own new UNIT total per order (tokens can cover >1 unit)
    skipped: list[dict] = []
    unmatched: list[dict] = []
    ambiguous: list[dict] = []
    already_recorded = 0

    for i, row in enumerate(rows, start=2):
        status_raw = str(row.get("status_raw") or "").strip()
        if status_raw.lower() not in DELIVERED_STATUS_WORDS:
            skipped.append({"row_number": i, "status": status_raw or "(blank)"})
            continue

        flyer_order_id = str(row.get("order_id_raw") or "").strip()
        tracking_id = str(row.get("tracking_id_raw") or row.get("delivery_tracking_id_raw") or "").strip()
        invoice_no = str(row.get("invoice_no_raw") or "").strip()

        # Order ID first - reliable and unambiguous whenever it names exactly one of our
        # orders. Only fall back to Tracking ID / Invoice No tokens when there's no Order ID
        # column, it didn't match anything, or it named a multi-item order (Order ID alone
        # can't tell which of that order's products this delivery is for).
        candidates_by_order_id = set(ordering_ids_by_order_id.get(flyer_order_id, [])) if flyer_order_id else set()
        candidates_by_tracking = set(token_index.get(tracking_id, [])) if tracking_id else set()
        candidates_by_invoice = set(token_index.get(invoice_no, [])) if invoice_no else set()

        if len(candidates_by_order_id) == 1:
            candidates = candidates_by_order_id
            matched_token = tracking_id or invoice_no or flyer_order_id
        else:
            candidates = candidates_by_tracking or candidates_by_invoice
            matched_token = tracking_id if candidates_by_tracking else invoice_no

        if not candidates:
            if len(candidates_by_order_id) > 1:
                matched_order_ids = sorted({by_ordering_id[oid][0] for oid in candidates_by_order_id})
                ambiguous.append(
                    {
                        "row_number": i,
                        "tracking_id": tracking_id or None,
                        "invoice_no": invoice_no or None,
                        "matched_orders": matched_order_ids,
                        "note": f"Order ID '{flyer_order_id}' has {len(candidates_by_order_id)} products on it "
                        "and this row has no Tracking ID/Invoice No already on file to tell them apart - "
                        "update this one by hand.",
                    }
                )
            else:
                unmatched.append(
                    {"row_number": i, "tracking_id": tracking_id or None, "invoice_no": invoice_no or None, "status": status_raw}
                )
            continue
        if len(candidates) > 1:
            matched_order_ids = sorted({by_ordering_id[oid][0] for oid in candidates})
            ambiguous.append(
                {"row_number": i, "tracking_id": tracking_id or None, "invoice_no": invoice_no or None, "matched_orders": matched_order_ids}
            )
            continue

        ordering_id = next(iter(candidates))
        order_id, current_status_id, quantity = by_ordering_id[ordering_id]
        already_have = existing_tokens.get(ordering_id, set())
        already_staged_here = staged_tokens.get(ordering_id, set())
        if matched_token in already_have or matched_token in already_staged_here:
            already_recorded += 1
            continue
        if current_status_id in terminal_ids and current_status_id != statuses["Delivered"]:
            ambiguous.append(
                {
                    "row_number": i,
                    "tracking_id": tracking_id or None,
                    "invoice_no": invoice_no or None,
                    "matched_orders": [order_id],
                    "note": f"Order is already '{next(n for n, sid in statuses.items() if sid == current_status_id)}' - not overwritten. Review by hand.",
                }
            )
            continue

        unit_qty = _parse_unit_quantity(row.get("qty_raw"))
        staged_tokens.setdefault(ordering_id, set()).add(matched_token)
        staged_quantities[ordering_id] = staged_quantities.get(ordering_id, 0) + unit_qty
        to_record.append(
            {
                "ordering_id": ordering_id,
                "order_id": order_id,
                "ref_token": matched_token,
                "quantity": unit_qty,
                "delivered_date": _parse_date(row.get("status_time_raw")),
                # Kept separately from ref_token (which is whichever one field the match was
                # actually made on) so BOTH end up recorded on the order below, not just one.
                "tracking_id": tracking_id or None,
                "invoice_no": invoice_no or None,
            }
        )

    # How many orders this file will move, and to what - computed from existing + newly staged
    # counts per order, so the preview shows exactly what confirm will do. Both sides are unit
    # QUANTITIES, not row/token counts - one token can itself cover more than one unit.
    orders_touched = sorted({u["ordering_id"] for u in to_record})
    newly_delivered = 0
    newly_partial = 0
    for ordering_id in orders_touched:
        _, current_status_id, quantity = by_ordering_id[ordering_id]
        total = existing_counts.get(ordering_id, 0) + staged_quantities.get(ordering_id, 0)
        if total >= quantity:
            newly_delivered += 1
        else:
            newly_partial += 1

    token = str(uuid.uuid4())
    _PENDING_FLYER_IMPORTS[token] = PendingFlyerImport(units=to_record)

    return {
        "import_token": token,
        "total_rows": len(rows),
        "delivered_rows": len(to_record) + len(unmatched) + len(ambiguous) + already_recorded,
        "applied_rows": len(to_record),
        # The real unit total - can differ from applied_rows whenever a matched row's own
        # Product Quantity is more than 1 (one Tracking ID covering several units at once).
        "new_unit_quantity": sum(u["quantity"] for u in to_record),
        "already_recorded_rows": already_recorded,
        "skipped_rows": len(skipped),
        "unmatched_rows": len(unmatched),
        "conflict_rows": len(ambiguous),
        "orders_now_delivered": newly_delivered,
        "orders_now_partial": newly_partial,
        "skipped": skipped[:200],
        "unmatched": unmatched,
        "conflicts": ambiguous,
    }


def confirm_flyer_import(db: Session, import_token: str, updated_by: int) -> dict:
    pending = _PENDING_FLYER_IMPORTS.get(import_token)
    if pending is None:
        raise ValueError("This import has expired or was already confirmed - please re-upload and preview again")

    statuses = {s.status_name: s.status_id for s in db.query(OrderStatus).all()}
    delivered_id = statuses["Delivered"]
    partial_id = statuses["Partially Delivered"]

    touched_ordering_ids: set[int] = set()
    new_tracking: dict[int, set[str]] = {}
    new_invoices: dict[int, set[str]] = {}
    for unit in pending.units:
        db.add(
            OrderDeliveryUnit(
                ordering_id=unit["ordering_id"],
                ref_token=unit["ref_token"],
                quantity=unit.get("quantity", 1),
                delivered_date=unit["delivered_date"],
            )
        )
        touched_ordering_ids.add(unit["ordering_id"])
        if unit.get("tracking_id"):
            new_tracking.setdefault(unit["ordering_id"], set()).add(unit["tracking_id"])
        if unit.get("invoice_no"):
            new_invoices.setdefault(unit["ordering_id"], set()).add(unit["invoice_no"])
    # Flush so the COUNT below sees the rows just added, then let the DB catch any race with
    # another concurrent flyer upload via the unique constraint rather than double-counting.
    db.flush()

    # Write the Tracking ID(s)/Invoice No(s) this flyer reported back onto each order - not
    # just its status. An order for several units can accumulate several of each across more
    # than one flyer file, so these are additive (merged with whatever's already there), never
    # overwritten outright.
    refs_to_update = set(new_tracking) | set(new_invoices)
    if refs_to_update:
        current_refs = {
            oid: (ship, inv)
            for oid, ship, inv in db.query(
                OrderingData.ordering_id, OrderingData.shipment_refs, OrderingData.invoice_refs
            )
            .filter(OrderingData.ordering_id.in_(refs_to_update))
            .all()
        }
        for oid in refs_to_update:
            cur_ship, cur_inv = current_refs.get(oid, (None, None))
            merged_ship = _merge_tokens(cur_ship, new_tracking.get(oid, set()))
            merged_inv = _merge_tokens(cur_inv, new_invoices.get(oid, set()))
            fields = {}
            if merged_ship != cur_ship:
                fields["shipment_refs"] = merged_ship
            if merged_inv != cur_inv:
                fields["invoice_refs"] = merged_inv
            if fields:
                fields["updated_by"] = updated_by
                db.query(OrderingData).filter(OrderingData.ordering_id == oid).update(fields)

    updated = 0
    if touched_ordering_ids:
        # SUM(quantity), not COUNT(*) - one recorded token can itself cover more than one
        # physical unit (see OrderDeliveryUnit.quantity / _parse_unit_quantity).
        counts = dict(
            db.query(OrderDeliveryUnit.ordering_id, func.coalesce(func.sum(OrderDeliveryUnit.quantity), 0))
            .filter(OrderDeliveryUnit.ordering_id.in_(touched_ordering_ids))
            .group_by(OrderDeliveryUnit.ordering_id)
            .all()
        )
        quantities = dict(
            db.query(OrderingData.ordering_id, OrderingData.quantity)
            .filter(OrderingData.ordering_id.in_(touched_ordering_ids))
            .all()
        )
        for ordering_id in touched_ordering_ids:
            confirmed = counts.get(ordering_id, 0)
            target_status_id = delivered_id if confirmed >= quantities[ordering_id] else partial_id
            result = (
                db.query(OrderingData)
                .filter(OrderingData.ordering_id == ordering_id)
                .update({"order_status_id": target_status_id, "updated_by": updated_by})
            )
            updated += result

    db.commit()
    del _PENDING_FLYER_IMPORTS[import_token]
    return {"updated": updated, "units_recorded": len(pending.units)}
