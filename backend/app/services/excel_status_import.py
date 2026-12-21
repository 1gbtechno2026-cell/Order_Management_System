"""The second-stage import from section 5 of the schema manifest: a small file of
order_id + a Delivered/Cancelled/Intransit quantity split, uploaded after the fact to move
orders from Placed to Delivered/Cancelled/etc. Same validate-preview-confirm shape as the
main order import.
"""

import re
import time
import uuid
from dataclasses import dataclass, field
from io import BytesIO

import pandas as pd
from sqlalchemy.orm import Session

from app.models.lookups import OrderStatus
from app.models.ordering_data import OrderingData
from app.services.import_helpers import SPLIT_STATUS_NAMES, parse_nonneg_int as _to_nonneg_int

STATUS_COLUMN_ALIASES = {
    "orderid": "order_id",
    "deliveredq": "delivered_qty",
    "deliveredqty": "delivered_qty",
    "deliveredquantity": "delivered_qty",
    "cancelq": "cancel_qty",
    "cancelqty": "cancel_qty",
    "cancelledqty": "cancel_qty",
    "cancelquantity": "cancel_qty",
    "cancelledquantity": "cancel_qty",
    "intqty": "int_qty",
    "intq": "int_qty",
    "intransitqty": "int_qty",
    "intransitquantity": "int_qty",
}

def _normalize_header(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h).strip().lower())


@dataclass
class PendingStatusImport:
    rows: list[dict]  # {order_id, split: {"Delivered": n, "Cancelled": n, "Intransit": n}}
    created_at: float = field(default_factory=time.time)


_PENDING_STATUS_IMPORTS: dict[str, PendingStatusImport] = {}


def preview_status_import(db: Session, file_bytes: bytes) -> dict:
    df = pd.read_excel(BytesIO(file_bytes), dtype=object)
    df.columns = [STATUS_COLUMN_ALIASES.get(_normalize_header(c), _normalize_header(c)) for c in df.columns]
    rows = df.to_dict(orient="records")

    existing_qty: dict[str, int] = {}
    for oid, qty in db.query(OrderingData.order_id, OrderingData.quantity).all():
        existing_qty[oid] = existing_qty.get(oid, 0) + qty

    matched: list[dict] = []
    unmatched: list[dict] = []
    for i, row in enumerate(rows, start=2):
        order_id = str(row.get("order_id") or "").strip()
        errors = []
        if not order_id:
            errors.append("Order ID is missing")
        elif order_id not in existing_qty:
            errors.append(f"No order found with Order ID '{order_id}'")

        # Every row is a Delivered/Cancelled/Intransit quantity split - a blank column
        # counts as 0, and the three must add up exactly to this order's total quantity
        # (a row that gives none of them fails that check instead of silently doing nothing).
        split: dict[str, int] = {}
        for key, label in SPLIT_STATUS_NAMES.items():
            n = _to_nonneg_int(row.get(key))
            if n is None:
                errors.append(f"'{label} Qty' value {row.get(key)!r} is not a whole number >= 0")
            else:
                split[label] = n
        if not errors and order_id in existing_qty:
            total = sum(split.values())
            expected = existing_qty[order_id]
            if total != expected:
                errors.append(
                    f"Delivered + Cancelled + Intransit = {total}, but this order's quantity is "
                    f"{expected} - they must add up exactly"
                )

        if errors:
            unmatched.append({"row_number": i, "errors": errors, "data": row})
        else:
            matched.append({"order_id": order_id, "split": split})

    token = str(uuid.uuid4())
    _PENDING_STATUS_IMPORTS[token] = PendingStatusImport(rows=matched)

    return {
        "import_token": token,
        "total_rows": len(rows),
        "matched_rows": len(matched),
        "unmatched_rows": len(unmatched),
        "unmatched": unmatched,
    }


def _largest_remainder_split(total: int, shares: list[int]) -> list[int]:
    """Divide `total` units across `shares` (each line's current quantity) in proportion,
    keeping every result a whole number that sums back to exactly `total` - a plain
    round() on each share independently can drift a unit off from the real total."""
    grand = sum(shares) or 1
    raw = [total * s / grand for s in shares]
    base = [int(x) for x in raw]
    remainder = total - sum(base)
    # Give the leftover units to the lines with the largest fractional part first.
    order = sorted(range(len(shares)), key=lambda i: raw[i] - base[i], reverse=True)
    for i in order[:remainder]:
        base[i] += 1
    return base


def _apply_split(db: Session, order_id: str, split: dict[str, int], status_by_name: dict[str, int], updated_by: int) -> int:
    """Full replace: delete every existing line for this Order ID and recreate it as up to
    3 lines (Delivered/Cancelled/Intransit), each keeping that line's own product/card/bank/
    company/platform - only quantity, unit_price*quantity and status change. A multi-product
    order splits each of its existing lines proportionally to that line's own quantity,
    since the upload gives one Delivered/Cancelled/Intransit split for the whole Order ID,
    not per product."""
    existing = db.query(OrderingData).filter(OrderingData.order_id == order_id).all()
    if not existing:
        return 0

    # Snapshot every field needed to recreate each line BEFORE deleting it - once a line is
    # deleted its ORM attributes aren't a safe thing to keep reading from.
    lines = [
        {
            "quantity": e.quantity, "platform_id": e.platform_id, "platform_account_id": e.platform_account_id,
            "variant_id": e.variant_id, "customer_type_id": e.customer_type_id, "billing_party_id": e.billing_party_id,
            "payment_method_id": e.payment_method_id, "card_id": e.card_id, "company_id": e.company_id,
            "bank_id": e.bank_id, "ordered_by": e.ordered_by, "created_by": e.created_by, "unit_price": e.unit_price,
            "pincode": e.pincode, "order_date": e.order_date, "order_source": e.order_source, "remarks": e.remarks,
            "shipment_refs": e.shipment_refs, "invoice_refs": e.invoice_refs,
        }
        for e in existing
    ]
    shares = [line["quantity"] for line in lines]

    # Delete-then-flush BEFORE adding the replacement rows: a status unchanged by this split
    # (e.g. already-Delivered staying Delivered) would otherwise insert a row with the same
    # (order_id, variant_id, order_status_id) the old row still holds - SQLAlchemy flushes
    # every INSERT before any DELETE in one commit, not in the order they were called, so
    # that collides with the UNIQUE constraint even though the end state is valid.
    for e in existing:
        db.delete(e)
    db.flush()

    nonzero = [(name, qty) for name, qty in split.items() if qty > 0]
    written = 0
    for status_name, status_total in nonzero:
        status_id = status_by_name[status_name]
        per_line = _largest_remainder_split(status_total, shares)
        for line, qty in zip(lines, per_line):
            if qty <= 0:
                continue
            db.add(
                OrderingData(
                    order_id=order_id, platform_id=line["platform_id"], platform_account_id=line["platform_account_id"],
                    variant_id=line["variant_id"], customer_type_id=line["customer_type_id"],
                    billing_party_id=line["billing_party_id"], payment_method_id=line["payment_method_id"],
                    card_id=line["card_id"], company_id=line["company_id"], bank_id=line["bank_id"],
                    order_status_id=status_id, ordered_by=line["ordered_by"], created_by=line["created_by"],
                    updated_by=updated_by, quantity=qty, unit_price=line["unit_price"],
                    total_amount=float(line["unit_price"]) * qty, pincode=line["pincode"], order_date=line["order_date"],
                    order_source=line["order_source"], remarks=line["remarks"],
                    shipment_refs=line["shipment_refs"], invoice_refs=line["invoice_refs"],
                )
            )
            written += 1
    return written


def confirm_status_import(db: Session, import_token: str, updated_by: int) -> dict:
    pending = _PENDING_STATUS_IMPORTS.get(import_token)
    if pending is None:
        raise ValueError("This import has expired or was already confirmed - please re-upload and preview again")

    status_by_name = {s.status_name: s.status_id for s in db.query(OrderStatus).all()}
    updated = 0
    split_orders = 0
    for row in pending.rows:
        written = _apply_split(db, row["order_id"], row["split"], status_by_name, updated_by)
        if written:
            split_orders += 1
            updated += written
    db.commit()
    del _PENDING_STATUS_IMPORTS[import_token]
    return {"updated": updated, "split_orders": split_orders}
