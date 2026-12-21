"""Reconciles a Flipkart "flyer" export against order_items / order_item_shipments.

Usage (from backend/):  python -m scripts.process_flipkart_flyer path/to/flyer.xlsx

Expected flyer columns (case-insensitive, extra columns are ignored):
    ORDER ID, TRACKING ID, INVOICE NO, CURRENT STATUS, PRODUCT NAME, PRODUCT QUANTITY

Column mapping:
    ORDER ID          -> looks up order_items for this orders.order_id
    TRACKING ID       -> order_item_shipments.tracking_id (also used as the
                         idempotency key - see ASSUMPTION 1 below)
    INVOICE NO        -> order_item_shipments.invoice_number
    CURRENT STATUS    -> gate: only rows that mean "delivered" are processed
                         at all (see ASSUMPTION 2)
    PRODUCT NAME      -> free text, used only to disambiguate which
                         order_item a multi-item order's row belongs to
    PRODUCT QUANTITY  -> order_item_shipments.delivered_quantity

order_items.delivered_quantity and item_status_id are NOT set directly here -
they're maintained automatically by the trg_sync_order_item_delivery trigger
already live in the database (see migrate_shipment_events_and_partial_delivery.sql).
This script's only job is to insert the right order_item_shipments row.

ASSUMPTIONS - flagged here rather than silently guessed, please correct if wrong:

  1. No separate per-row "flyer reference id" column was given in this
     column list, though an earlier sample of the real export had one as its
     very first column (something like "FKMART REFERENCE ID"). This script
     uses TRACKING ID as the idempotency key instead. If your real file has
     a distinct reference id, set FLYER_REFERENCE_COLUMN to it below - it's
     the more correct key if a tracking id could ever legitimately repeat
     (e.g. a reused AWB), which TRACKING ID alone can't distinguish.

  2. "Delivered" detection (_is_delivered_status) treats a CURRENT STATUS
     value as a delivery event only when it normalizes exactly to
     "delivered". Everything else (Out_For_Delivery, Undelivered_Unable,
     Delivery_Updated, ...) is skipped here on purpose - per your workflow,
     ONP and every other status comes from the separate Order/Status upload,
     not the flyer. Adjust the function if Flipkart's real status strings
     need a different match.
"""

from __future__ import annotations

import logging
import re
import sys
from dataclasses import dataclass, field

import pandas as pd
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.database import SessionLocal
from app.models.order_v2 import OrderItem, OrderItemShipment
from app.models.product import ProductVariant

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

FLYER_REFERENCE_COLUMN = "TRACKING ID"  # see ASSUMPTION 1 above

# A candidate variant must describe at least this much of itself in the
# flyer's PRODUCT NAME text to be considered a match at all...
MIN_CONFIDENT_SCORE = 0.6
# ...and must beat the next-best candidate by at least this much, or it's
# too close to call automatically and goes to the unmatched queue instead.
MIN_SCORE_MARGIN = 0.15


@dataclass
class UnmatchedRow:
    order_id: str
    reason: str
    raw_row: dict = field(default_factory=dict)


def _is_delivered_status(raw_status: str | None) -> bool:
    """True only for a flyer row that represents an actual delivery event -
    see ASSUMPTION 2 in the module docstring."""
    if not raw_status:
        return False
    normalized = re.sub(r"[^a-z]", "", str(raw_status).strip().lower())
    return normalized == "delivered"


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (text or "").lower()))


def _variant_search_text(variant: ProductVariant) -> str:
    """A normalized description of this variant, built from real master data
    (Brand > Model > spec > color) - what the flyer's free-text PRODUCT NAME
    gets checked against."""
    model = variant.model
    brand = model.brand if model else None
    parts = [
        brand.brand_name if brand else "",
        model.model_name if model else "",
        variant.variant_spec or "",
        variant.color or "",
    ]
    return " ".join(p for p in parts if p)


def _match_score(product_name: str, variant: ProductVariant) -> float:
    """Fraction of the variant's own identifying words that actually appear
    in the flyer's PRODUCT NAME - not a generic string-similarity ratio,
    which word order and Flipkart's own catalog boilerplate would throw off.
    This asks the more specific, more reliable question: "are this variant's
    words present in the flyer text at all?"
    """
    variant_tokens = _tokenize(_variant_search_text(variant))
    if not variant_tokens:
        return 0.0
    flyer_tokens = _tokenize(product_name)
    return len(variant_tokens & flyer_tokens) / len(variant_tokens)


def _best_match(product_name: str, candidates: list[OrderItem]) -> tuple[OrderItem | None, str]:
    """Returns (matched_item, "") on a confident match, or (None, reason)."""
    scored = sorted(
        ((item, _match_score(product_name, item.variant)) for item in candidates),
        key=lambda pair: -pair[1],
    )
    best_item, best_score = scored[0]
    runner_up_score = scored[1][1] if len(scored) > 1 else 0.0

    if best_score < MIN_CONFIDENT_SCORE:
        return None, f"best match score {best_score:.2f} below threshold {MIN_CONFIDENT_SCORE}"
    if best_score - runner_up_score < MIN_SCORE_MARGIN:
        return None, f"ambiguous: top two scores {best_score:.2f} vs {runner_up_score:.2f} too close to call"
    return best_item, ""


def _record_delivery(db: Session, item: OrderItem, row: "pd.Series") -> tuple[bool, str]:
    """Inserts one shipment event for this item, isolated in its own
    SAVEPOINT so a single bad row can't roll back the rest of the batch.
    order_items.delivered_quantity/item_status_id are updated automatically
    by the DB trigger once this commits - this function never touches them
    directly.
    """
    reference_id = str(row[FLYER_REFERENCE_COLUMN]).strip()
    if not reference_id or reference_id.lower() == "nan":
        return False, f"{FLYER_REFERENCE_COLUMN} is blank"

    raw_qty = row.get("PRODUCT QUANTITY")
    try:
        quantity = int(raw_qty)
        if quantity <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return False, f"PRODUCT QUANTITY '{raw_qty}' is not a positive whole number"

    # Cheap pre-check so a routinely-overlapping re-upload doesn't even reach
    # the database as a failed INSERT - the UNIQUE constraint is still the
    # actual guarantee (see the try/except below), this just avoids noise.
    if db.query(OrderItemShipment.id).filter_by(flyer_reference_id=reference_id).first():
        return False, f"already imported (flyer reference {reference_id})"

    invoice_no = row.get("INVOICE NO")
    try:
        with db.begin_nested():  # SAVEPOINT
            db.add(
                OrderItemShipment(
                    order_item_id=item.id,
                    flyer_reference_id=reference_id,
                    tracking_id=str(row["TRACKING ID"]).strip(),
                    invoice_number=(str(invoice_no).strip() if pd.notna(invoice_no) else None),
                    delivered_quantity=quantity,
                )
            )
            db.flush()  # force the INSERT (and the trigger + CHECK constraints) to run now
    except IntegrityError as exc:
        return False, f"database rejected this row: {exc.orig}"
    return True, ""


def process_flyer(file_path: str, db: Session | None = None) -> list[UnmatchedRow]:
    df = pd.read_excel(file_path, dtype=object)
    df.columns = [str(c).strip().upper() for c in df.columns]

    required = {"ORDER ID", "TRACKING ID", "INVOICE NO", "CURRENT STATUS", "PRODUCT NAME", "PRODUCT QUANTITY"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Flyer file is missing expected column(s): {sorted(missing)}")

    unmatched: list[UnmatchedRow] = []
    owns_session = db is None
    db = db or SessionLocal()
    processed = 0
    skipped_not_delivered = 0

    try:
        for order_id, group in df.groupby("ORDER ID"):
            order_id = str(order_id).strip()
            items = (
                db.query(OrderItem)
                .options(joinedload(OrderItem.variant).joinedload(ProductVariant.model))
                .filter(OrderItem.order_id == order_id)
                .all()
            )

            if not items:
                for _, row in group.iterrows():
                    if _is_delivered_status(row.get("CURRENT STATUS")):
                        unmatched.append(UnmatchedRow(order_id, "Order ID not found in order_items", row.to_dict()))
                continue

            for _, row in group.iterrows():
                if not _is_delivered_status(row.get("CURRENT STATUS")):
                    skipped_not_delivered += 1
                    continue

                if len(items) == 1:
                    # Fast path - only one product on this order, nothing to disambiguate.
                    matched_item, reason = items[0], ""
                else:
                    matched_item, reason = _best_match(str(row.get("PRODUCT NAME", "")), items)

                if matched_item is None:
                    unmatched.append(UnmatchedRow(order_id, reason, row.to_dict()))
                    continue

                ok, reason = _record_delivery(db, matched_item, row)
                if not ok:
                    unmatched.append(UnmatchedRow(order_id, reason, row.to_dict()))
                else:
                    processed += 1

        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        if owns_session:
            db.close()

    logger.info("Processed %d delivery row(s); skipped %d non-delivery row(s).", processed, skipped_not_delivered)
    if unmatched:
        logger.warning("%d row(s) need manual reconciliation - see the returned list.", len(unmatched))
    return unmatched


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)

    unmatched = process_flyer(sys.argv[1])
    if unmatched:
        print(f"\n{len(unmatched)} row(s) could not be matched automatically:")
        for row in unmatched:
            print(f"  order_id={row.order_id!r}: {row.reason}")


if __name__ == "__main__":
    main()
