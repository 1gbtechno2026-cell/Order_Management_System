"""Excel import for orders and for bulk status updates.

Both follow the same shape required by the spec: upload -> validate every row -> show a
preview with counts and per-row errors -> only on explicit confirm does anything get written
to PostgreSQL. Nothing is inserted or updated during preview.

Validated rows from a preview are kept in memory, keyed by a one-time `import_token`, and are
re-validated (not blindly trusted) at confirm time in case master data changed in between.
"""

import re
import time
import uuid
from dataclasses import dataclass, field
from io import BytesIO

import pandas as pd
from sqlalchemy.orm import Session

from app.models.funds import Bank, Company
from app.models.import_batch import OrderImportBatch
from app.models.lookups import BillingParty, CustomerType, OrderStatus, PaymentMethod
from app.models.ordering_data import OrderingData
from app.models.payment_card import PaymentCard
from app.models.platform import OrderingPlatform, PlatformAccount
from app.models.product import ProductModel, ProductVariant
from app.models.user import User
from app.services.encryption import fingerprint_card_number
from app.services.import_helpers import (
    SPLIT_STATUS_NAMES,
    clean_str as _clean_str,
    dedupe_refs as _dedupe_refs,
    parse_date as _parse_date,
    parse_nonneg_int as _parse_nonneg_int,
)
from app.services.lookup_resolver import (
    _looks_like_card_number,
    begin_new_parent_warnings,
    resolve_or_create_billing_party,
    resolve_or_create_card,
    resolve_or_create_platform_account,
)

PENDING_TTL_SECONDS = 3600


def _norm(value: str | None) -> str:
    return (value or "").strip().lower()


@dataclass
class ImportCaches:
    """Every read-only master-data lookup an order row needs, loaded ONCE per import instead
    of once per row. Validating a 9,000-row file used to run ~8 individual SELECT queries per
    row (platform, product, employee, bank, company, status, ...) - tens of thousands of
    round trips for one file. These dicts turn that into a handful of bulk queries up front
    plus plain Python dict lookups per row, which is what preview/confirm were actually slow
    on. Keyed by the same case-insensitive match `.ilike(x.strip())` used to do, so behavior
    (including error messages) is unchanged - just fast."""

    platforms: dict[str, int]
    users: dict[str, int]
    payment_methods: dict[str, int]
    banks: dict[str, int]
    companies: dict[str, int]
    customer_types: dict[str, int]
    variants_by_code: dict[str, int]
    variants_by_mvc: dict[tuple[str, str, str], int]
    billing_by_code: dict[str, tuple[int, str | None]]
    billing_by_pincode: dict[str, list[tuple[int, str, str | None]]]


def _build_import_caches(db: Session) -> ImportCaches:
    variants_by_mvc = {
        (_norm(model), _norm(spec), _norm(color)): vid
        for model, spec, color, vid in (
            db.query(ProductModel.model_name, ProductVariant.variant_spec, ProductVariant.color, ProductVariant.variant_id)
            .join(ProductModel, ProductVariant.model_id == ProductModel.model_id)
            .all()
        )
    }
    billing_by_pincode: dict[str, list[tuple[int, str, str | None]]] = {}
    for bpid, gst_name_val, gst_no_val, pincode_val in (
        db.query(BillingParty.billing_party_id, BillingParty.gst_name, BillingParty.gst_no, BillingParty.pincode)
        .filter(BillingParty.pincode.isnot(None))
        .all()
    ):
        billing_by_pincode.setdefault(pincode_val, []).append((bpid, _norm(gst_name_val), gst_no_val))
    return ImportCaches(
        platforms={_norm(n): i for i, n in db.query(OrderingPlatform.platform_id, OrderingPlatform.platform_name).all()},
        users={_norm(n): i for i, n in db.query(User.user_id, User.name).all()},
        payment_methods={_norm(n): i for i, n in db.query(PaymentMethod.payment_method_id, PaymentMethod.method_name).all()},
        banks={_norm(n): i for i, n in db.query(Bank.bank_id, Bank.bank_name).all()},
        companies={_norm(n): i for i, n in db.query(Company.company_id, Company.company_name).all()},
        customer_types={_norm(n): i for i, n in db.query(CustomerType.customer_type_id, CustomerType.customer_type).all()},
        variants_by_code={_norm(sku): vid for sku, vid in db.query(ProductVariant.sku, ProductVariant.variant_id).all()},
        variants_by_mvc=variants_by_mvc,
        billing_by_code={
            _norm(code): (bpid, pincode)
            for code, bpid, pincode in (
                db.query(BillingParty.billing_code, BillingParty.billing_party_id, BillingParty.pincode)
                .filter(BillingParty.billing_code.isnot(None))
                .all()
            )
        },
        billing_by_pincode=billing_by_pincode,
    )

ORDER_COLUMN_ALIASES = {
    "orderid": "order_id",
    "orderdate": "order_date",
    "date": "order_date",
    "platform": "platform_name_raw",
    "code": "variant_code",
    "modelcode": "variant_code",  # the template's actual column header now
    "sku": "variant_code",
    "variantcode": "variant_code",
    "productcode": "variant_code",
    "model": "model",
    "variant": "variant",
    "verient": "variant",
    "color": "color",
    "colour": "color",
    "quantity": "quantity",
    "qty": "quantity",
    # The uploaded amount is the TOTAL for the line - unit price is calculated
    # (total / quantity), never the other way around. See _validate_row.
    "amount": "total_amount_raw",
    "totalamount": "total_amount_raw",
    "total": "total_amount_raw",
    "platformid": "platform_account_raw",
    "platformids": "platform_account_raw",
    "platformnumber": "platform_phone_raw",
    "platformnumbers": "platform_phone_raw",
    "pincode": "pincode",
    "gstno": "gst_no",
    "gstnumber": "gst_no",
    "gstname": "gst_name",
    "gstcode": "billing_code_raw",
    "billingcode": "billing_code_raw",
    "customercode": "billing_code_raw",
    "partycode": "billing_code_raw",
    "orderby": "order_by",
    "orderedby": "order_by",
    "paymentmethod": "payment_method",
    "paymentmathod": "payment_method",
    "orderingmethod": "customer_type",
    "orderingmethon": "customer_type",
    "customertype": "customer_type",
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
    "bank": "bank_name_raw",
    "bankname": "bank_name_raw",
    "company": "company_name_raw",
    "companyname": "company_name_raw",
    "parentcard": "parent_card",
    "parentcardno": "parent_card",
    "parentcardnumber": "parent_card",
    "parentcardloginid": "parent_card",  # this column's actual template header now
    "loginid": "parent_card",  # accepted alone too, in case a file only ever has RTGS/ONI rows
    "childcard": "child_card",
    "childcardno": "child_card",
    "childcardnumber": "child_card",
    "shipmentid": "shipment_refs",
    "shipmentids": "shipment_refs",
    "trackingid": "shipment_refs",
    "trackingids": "shipment_refs",
    "invoices": "invoice_refs",
    "invoiceno": "invoice_refs",
    "invoicenos": "invoice_refs",
    "invoicenumber": "invoice_refs",
    "invoicenumbers": "invoice_refs",
}


def _normalize_header(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h).strip().lower())


def _read_excel_rows(file_bytes: bytes) -> list[dict]:
    df = pd.read_excel(BytesIO(file_bytes), dtype=object)
    df.columns = [ORDER_COLUMN_ALIASES.get(_normalize_header(c), _normalize_header(c)) for c in df.columns]
    return df.to_dict(orient="records")


_LABEL_TO_SPLIT_KEY = {label: key for key, label in SPLIT_STATUS_NAMES.items()}


def _expand_multi_code_rows(rows: list[dict]) -> list[tuple[int, dict]]:
    """A real order sometimes covers more than one product under a single Order ID - e.g.
    one customer order for 2 different iPhone colors - and the source file represents that
    as ONE row with several Codes jammed into the Code cell, separated by a slash or a
    comma (e.g. 'APP-I17-256G-BLK/APP-IPHONE16P-256G-PNK' or the same with ','), rather
    than one row per product. Both separators are accepted since different source files
    use different conventions - never both at once in the same cell, since a code itself
    never contains either character. This isn't a data error - OrderingData already
    supports several line items sharing one Order ID (UniqueConstraint("order_id",
    "variant_id") - see _validate_row) - so such a row is split here into one logical row
    per Code, each keeping every other column (Order ID, Platform, Payment, ...) identical
    and getting an even share of the original Quantity and Amount. Every split piece
    reports the SAME row_number as the original Excel row, since that's the row the user
    would look at to fix something.

    Only ever splits Quantity/Amount when that split is unambiguous (Quantity divides evenly
    across the Codes) - otherwise the row is left exactly as-is and falls through to the
    normal "No product variant matches Code='A/B'" validation error, rather than silently
    guessing at a quantity split that might be wrong.

    A Code can itself repeat in the cell (e.g. 'WHT,WHT,PNK,PNK' for 2 white + 2 pink under
    one Order ID) - every occurrence still gets its even share of Quantity/Amount, but all
    occurrences of the SAME code are merged into one piece (quantity=2 for WHT here), never
    emitted as separate same-code pieces - those would carry the identical (order_id,
    variant_id) key and get rejected downstream as duplicates of each other, which they
    are not (OrderingData has no per-unit row - one product under one order_id/status is
    always one row, however many units it covers).

    Delivered/Cancel/Intransit Qty are given as ONE total for the whole multi-code row, same
    convention as Quantity/Amount - but WHICH code got which outcome isn't in the file at
    all. Per the business's own call (per-product outcome isn't tracked yet), this is
    resolved with a FIFO assumption: outcomes are handed out to codes in the order both are
    listed, Delivered units first, then Cancelled, then Intransit (the template's own column
    order) - e.g. 2 codes with Delivered=1/Cancelled=1 assigns the first-listed code
    Delivered, the second Cancelled. A row where more than one outcome is actually present
    (so some cross-code assumption was necessarily made) is tagged `_fifo_assumed` so
    confirm_order_import can warn exactly which orders used the assumption, without
    blocking the import on it."""
    expanded: list[tuple[int, dict]] = []
    for i, row in enumerate(rows, start=2):  # row 1 is the header in the original file
        raw_code = row.get("variant_code")
        codes = [c.strip() for c in re.split(r"[/,]", str(raw_code)) if c.strip()] if raw_code and re.search(r"[/,]", str(raw_code)) else []
        if len(codes) < 2:
            expanded.append((i, row))
            continue

        raw_qty, raw_amt = row.get("quantity"), row.get("total_amount_raw")
        try:
            total_qty = int(float(raw_qty))
            total_amt = float(raw_amt)
        except (TypeError, ValueError):
            expanded.append((i, row))
            continue

        if total_qty <= 0 or total_qty % len(codes) != 0:
            expanded.append((i, row))
            continue

        counts: dict[str, int] = {}
        parse_failed = False
        for key, label in SPLIT_STATUS_NAMES.items():
            n = _parse_nonneg_int(row.get(key))
            if n is None:
                parse_failed = True
                break
            counts[label] = n
        if parse_failed:
            expanded.append((i, row))
            continue

        split_qty = total_qty // len(codes)
        split_amt = total_amt / len(codes)
        unique_codes = list(dict.fromkeys(codes))  # de-duplicated, first-seen order preserved

        if sum(counts.values()) != total_qty:
            # A real mismatch (the three columns don't add up to Quantity at all) - not
            # something FIFO can paper over. Split Quantity/Amount only and leave the
            # split-status columns untouched, so the normal per-row check reports the real
            # total vs Quantity mismatch rather than this function guessing at it.
            for code in unique_codes:
                occurrences = codes.count(code)
                piece = dict(
                    row, variant_code=code, quantity=split_qty * occurrences, total_amount_raw=split_amt * occurrences
                )
                expanded.append((i, piece))
            continue

        flat = [label for label in SPLIT_STATUS_NAMES.values() for _ in range(counts[label])]
        fifo_assumed = sum(1 for label in SPLIT_STATUS_NAMES.values() if counts[label] > 0) > 1
        cursor = 0
        for code in unique_codes:
            occurrences = codes.count(code)
            qty_for_code = split_qty * occurrences
            chunk = flat[cursor : cursor + qty_for_code]
            cursor += qty_for_code
            piece_split = {_LABEL_TO_SPLIT_KEY[label]: chunk.count(label) for label in SPLIT_STATUS_NAMES.values()}
            piece = dict(
                row, variant_code=code, quantity=qty_for_code, total_amount_raw=split_amt * occurrences, **piece_split
            )
            if fifo_assumed:
                piece["_fifo_assumed"] = True
            expanded.append((i, piece))
    return expanded


@dataclass
class RowResult:
    row_number: int
    ok: bool
    duplicate: bool = False
    errors: list[str] = field(default_factory=list)
    cleaned: dict | None = None
    raw: dict | None = None


def _validate_row(
    row: dict,
    row_number: int,
    default_platform_id: int | None,
    default_ordered_by: int | None,
    default_company_id: int | None,
    existing_keys: set[tuple[str, int]],
    seen_keys: set[tuple[str, int]],
    caches: ImportCaches,
) -> RowResult:
    errors: list[str] = []
    order_id = _clean_str(row.get("order_id"))
    if not order_id:
        errors.append("Order ID is missing")

    # Platform is per-row when the file provides one; the import screen's selection is
    # only a fallback for rows that leave it blank.
    platform_name = _clean_str(row.get("platform_name_raw"))
    platform_id = None
    if platform_name:
        platform_id = caches.platforms.get(_norm(platform_name))
        if platform_id is None:
            errors.append(f"Unknown platform '{platform_name}' - add it under Master Data > Platforms first")
    elif default_platform_id:
        platform_id = default_platform_id
    else:
        errors.append("Platform is missing (and no default platform was selected for this import)")

    # Code (product_variant.sku) is the preferred, error-resistant way to identify the
    # exact item - when given, it wins outright and Model/Variant/Color aren't required.
    variant_code = _clean_str(row.get("variant_code"))
    model = _clean_str(row.get("model"))
    variant = _clean_str(row.get("variant"))
    color = _clean_str(row.get("color"))

    variant_id = None
    if variant_code:
        variant_id = caches.variants_by_code.get(_norm(variant_code))
        if variant_id is None:
            # Looks like a multi-code cell (see _expand_multi_code_rows) that never got
            # split, because Quantity didn't divide evenly across the codes listed - by far
            # the most common reason this lookup fails, and a confusing one to debug from
            # "No product variant matches" alone, since every individual code is usually
            # valid. Naming the real cause here saves a round trip every time a source file's
            # Quantity doesn't match its code count.
            codes_in_cell = [c.strip() for c in re.split(r"[/,]", variant_code) if c.strip()]
            if len(codes_in_cell) >= 2:
                errors.append(
                    f"Code lists {len(codes_in_cell)} products ({', '.join(codes_in_cell)}) but Quantity "
                    f"={row.get('quantity')!r} doesn't divide evenly across them, so they couldn't be split "
                    "into separate line items - fix the Quantity for this row (it must be a multiple of "
                    f"{len(codes_in_cell)}), or list this order as separate rows yourself"
                )
            else:
                errors.append(f"No product variant matches Code='{variant_code}' - check Master Data > Variants")
    elif model and variant and color:
        variant_id = caches.variants_by_mvc.get((_norm(model), _norm(variant), _norm(color)))
        if variant_id is None:
            errors.append(
                f"No product variant matches Model='{model}', Variant='{variant}', Color='{color}' - "
                "add it under Master Data > Variants first"
            )
    else:
        for label, value in (("Model", model), ("Variant", variant), ("Color", color)):
            if not value:
                errors.append(f"{label} is missing (or provide a Code instead)")

    # Duplicate means the same Order ID AND the same product were already imported - a real
    # order that places two different products under one Order ID is not a duplicate, it's
    # two valid line items (see UniqueConstraint("order_id", "variant_id") on OrderingData).
    # Same Order ID + same product repeated is still rejected. When the product itself
    # couldn't be resolved above, there's no key to check yet - the row falls through to the
    # "errors" branch below on its own. Tracked as two separate checks (not just one combined
    # bool) purely so the eventual message can say WHICH kind of duplicate this is - already
    # sitting in the database from an earlier import, vs. this exact Order ID + product simply
    # being listed more than once in the file being uploaded right now - since those call for
    # different fixes and "Duplicate Order ID" alone left that to guesswork.
    in_db_already = bool(order_id) and variant_id is not None and (order_id, variant_id) in existing_keys
    in_file_already = bool(order_id) and variant_id is not None and (order_id, variant_id) in seen_keys
    is_duplicate = in_db_already or in_file_already

    quantity = None
    raw_qty = row.get("quantity")
    if raw_qty is None or (isinstance(raw_qty, float) and pd.isna(raw_qty)):
        errors.append("Quantity is missing")
    else:
        try:
            quantity = int(float(raw_qty))
            if quantity <= 0:
                errors.append("Quantity must be greater than 0")
        except (ValueError, TypeError):
            errors.append(f"Quantity '{raw_qty}' is not a whole number")

    # The uploaded value is the line's TOTAL - unit price is derived (total / quantity),
    # confirmed as the actual convention this business uses.
    total_amount = None
    raw_total = row.get("total_amount_raw")
    if raw_total is None or (isinstance(raw_total, float) and pd.isna(raw_total)):
        errors.append("Amount is missing")
    else:
        try:
            total_amount = float(raw_total)
            if total_amount < 0:
                errors.append("Amount cannot be negative")
        except (ValueError, TypeError):
            errors.append(f"Amount '{raw_total}' is not a number")

    order_date = _parse_date(row.get("order_date"))
    if order_date is None:
        errors.append(f"Order Date '{row.get('order_date')}' could not be understood")

    # Not resolved here - like billing_party below, a new Platform Account is created
    # rather than rejected, and that creation is deferred to the side-effect-free-preview-
    # safe confirm step. The phone number is optional - only some Platform IDs have one -
    # and only ever applied when that account is newly created (see resolve_or_create_
    # platform_account), never patched onto an existing one.
    account_raw = _clean_str(row.get("platform_account_raw"))
    platform_phone_raw = _clean_str(row.get("platform_phone_raw"))

    # A GST Code, when given, resolves straight to an existing Billing Party - this is a
    # lookup only (unlike GST No./Name below), since a bare code carries no real GST
    # details to create a new party from if it isn't found. Its stored Pincode is used
    # unless the row gives its own Pincode explicitly.
    pincode = _clean_str(row.get("pincode"))
    billing_code = _clean_str(row.get("billing_code_raw"))
    billing_party_id_from_code = None
    gst_no = _clean_str(row.get("gst_no"))
    gst_name = _clean_str(row.get("gst_name"))
    if billing_code:
        found = caches.billing_by_code.get(_norm(billing_code))
        if found is None:
            errors.append(f"No billing party matches Code='{billing_code}' - check Master Data > Billing Parties")
        else:
            billing_party_id_from_code, party_pincode = found
            if not pincode:
                pincode = party_pincode
        gst_no = None
        gst_name = None

    # A GST Name given WITHOUT a GST No. would otherwise spawn a brand new, incomplete
    # Billing Party below (resolve_or_create_billing_party can't dedupe on name alone) -
    # the same orphan-master-data problem already seen elsewhere in this system. Pincode
    # alone can't drive this lookup either - e.g. 122016 is shared by 7 unrelated
    # companies' GST registrations - so match on the name fragment AND the pincode
    # together against existing parties at that pincode (e.g. "DASHMOBILE" + 122016
    # uniquely finds DASHMOBILES PRIVATE LIMITED's real, already-registered GST No.).
    # Falls through to the normal create-new path if that doesn't resolve to exactly one.
    if not billing_party_id_from_code and not gst_no and gst_name and pincode:
        name_norm = _norm(gst_name)
        candidates = [
            (bpid, party_gst_no)
            for bpid, party_name_norm, party_gst_no in caches.billing_by_pincode.get(pincode, [])
            if party_name_norm and (name_norm in party_name_norm or party_name_norm in name_norm)
        ]
        if len(candidates) == 1:
            billing_party_id_from_code, gst_no = candidates[0]
            gst_name = None

    # Required - every order here is expected to have a GST party on file (a Code, or a
    # GST No./Name to create/match one from), not fall through to the "No GST / B2C"
    # catch-all. Rejecting an incomplete row here is a row the file is missing GST for, not
    # a legitimate B2C sale without one - the business has confirmed it never has the latter.
    if not billing_party_id_from_code and not gst_no and not gst_name:
        errors.append("GST No./Name (or a GST Code) is missing - every order needs a billing party on file")

    ordered_by_name = _clean_str(row.get("order_by"))
    ordered_by_id = None
    if ordered_by_name:
        ordered_by_id = caches.users.get(_norm(ordered_by_name))
        if ordered_by_id is None:
            errors.append(f"Unknown employee '{ordered_by_name}' in 'Order By' - add them under Users first")
    elif default_ordered_by:
        ordered_by_id = default_ordered_by
    else:
        errors.append("No 'Order By' value and no default employee selected for this import")

    # BOB is the business's automation tool, not a person - any order it placed is Automation
    # regardless of which Source was picked on the import screen (that screen's selector is
    # only a default for everything else in the file). Confirmed this rule after the same
    # "BOB orders mis-tagged Manual" fix had to be done by hand twice - a per-row override
    # here means a future upload never needs that manual correction again.
    order_source_override = "Automation" if ordered_by_id and ordered_by_id == caches.users.get("bob") else None

    payment_method_id = None
    method_name = _clean_str(row.get("payment_method"))
    if method_name:
        payment_method_id = caches.payment_methods.get(_norm(method_name))
        if payment_method_id is None:
            errors.append(f"Unknown payment method '{method_name}' - add it under Master Data > Payment Methods")

    customer_type_id = None
    type_name = _clean_str(row.get("customer_type"))
    if type_name:
        customer_type_id = caches.customer_types.get(_norm(type_name))
        if customer_type_id is None:
            errors.append(f"Unknown customer type '{type_name}' - expected B2B or B2C")

    # Every row states its exact outcome as a Delivered/Cancelled/Intransit quantity split
    # instead of a single Status label - a blank column counts as 0, and the three must add
    # up exactly to Quantity (a fresh order not yet shipped puts its whole Quantity under
    # Intransit Qty, rather than defaulting silently to some "Placed" status).
    split_qty: dict[str, int] = {}
    split_has_errors = False
    for key, label in SPLIT_STATUS_NAMES.items():
        n = _parse_nonneg_int(row.get(key))
        if n is None:
            errors.append(f"'{label} Qty' value {row.get(key)!r} is not a whole number >= 0")
            split_has_errors = True
        else:
            split_qty[label] = n
    if quantity is not None and not split_has_errors:
        total_split = sum(split_qty.values())
        if total_split != quantity:
            errors.append(
                f"Delivered + Cancelled + Intransit Qty = {total_split}, but Quantity = {quantity} - "
                "they must add up exactly"
            )

    # Not resolved here - like billing_party_id and platform_account_id, a new card
    # (virtual cards are typically generated fresh per batch/vendor, never reused) is
    # created rather than rejected; see confirm_order_import for the parent+child handling.
    parent_card_raw = _clean_str(row.get("parent_card"))
    child_card_raw = _clean_str(row.get("child_card"))

    # Bank is a strict lookup (unlike GST/Account/Card) - see resolve_bank_by_name for why
    # a typo here can't be allowed to silently create a new bucket that never reconciles.
    bank_name_raw = _clean_str(row.get("bank_name_raw"))
    bank_id = None
    if bank_name_raw:
        bank_id = caches.banks.get(_norm(bank_name_raw))
        if bank_id is None:
            errors.append(f"Unknown bank '{bank_name_raw}' - add it under Master Data > Banks first")

    # Company has no column in the standard sheet - it's almost always the same for every
    # row in a batch, so it's picked once as a Default Company on the import screen instead
    # (same idea as Default Platform/Default Order By). A row-level "Company" column is
    # still honored if present (some integrations may want per-row control), and wins over
    # the default when given. The default only applies to non-COD rows (below) - a COD
    # order shouldn't pick up a Company from the default screen selector when the row
    # itself never asked for one, since COD genuinely has neither.
    company_name_raw = _clean_str(row.get("company_name_raw"))
    company_id = None
    if company_name_raw:
        company_id = caches.companies.get(_norm(company_name_raw))
        if company_id is None:
            errors.append(f"Unknown company '{company_name_raw}' - add it under Master Data > Companies first")

    # Every payment method except COD moves real company funds out of a bank account -
    # COD is the one method where the company itself pays nothing at order time (cash is
    # collected from the customer on delivery), so Bank/Company don't apply to it.
    if method_name and method_name.strip().lower() != "cod":
        if not company_id and default_company_id:
            company_id = default_company_id
        if not bank_name_raw:
            errors.append("Bank is required when Payment Method is not COD")
        if not company_id:
            errors.append(
                "Company is required when Payment Method is not COD "
                "(select a Default Company on the import screen, or add a Company column)"
            )

    # Parent Card is mandatory for Card payments (a card label/reference) and, the same
    # column doing double duty, for RTGS payments too - there it holds the net banking
    # Login ID instead of a card label, since RTGS orders (ONI) never involve a card at
    # all. Same resolve_or_create_card path either way: it only ever stores a label, never
    # an actual card number, so a login ID fits it exactly as-is. COD orders involve neither.
    if method_name and method_name.strip().lower() in ("card", "rtgs") and not parent_card_raw:
        label = "Login ID" if method_name.strip().lower() == "rtgs" else "Parent Card No."
        errors.append(f"{label} is required when Payment Method is {method_name.strip()}")

    if is_duplicate:
        product_label = variant_code or " / ".join(v for v in (model, variant, color) if v)
        where = (
            "was already imported in an earlier upload"
            if in_db_already
            else "is listed more than once in this file"
        )
        message = f"Duplicate Order ID + Product - '{order_id}' / '{product_label}' {where}"
        return RowResult(row_number=row_number, ok=False, duplicate=True, errors=[message], raw=row)

    if errors:
        return RowResult(row_number=row_number, ok=False, errors=errors, raw=row)

    unit_price = total_amount / quantity

    cleaned = {
        "order_id": order_id,
        "platform_id": platform_id,
        "platform_account_raw": account_raw,
        "platform_phone_raw": platform_phone_raw,
        "variant_id": variant_id,
        "customer_type_id": customer_type_id,
        "split_qty": split_qty,
        "fifo_assumed": bool(row.get("_fifo_assumed")),
        # A code-resolved billing_party_id is already final (see above) - gst_no/gst_name
        # are deliberately left unresolved when no code was given, since that's the one
        # path an import can create a new row for, looked up (and possibly created) for
        # real at confirm time, not during this side-effect-free preview.
        "billing_party_id_from_code": billing_party_id_from_code,
        "gst_no": gst_no,
        "gst_name": gst_name,
        "payment_method_id": payment_method_id,
        "parent_card_raw": parent_card_raw,
        "child_card_raw": child_card_raw,
        # For a Card order these become the row's fallback when the Parent/Child Card
        # needs to be freshly created; for any other payment method they go straight onto
        # the order itself - see confirm_order_import.
        "bank_id": bank_id,
        "company_id": company_id,
        "ordered_by": ordered_by_id,
        "order_source_override": order_source_override,
        "quantity": quantity,
        "unit_price": unit_price,
        "total_amount": total_amount,
        "pincode": pincode,
        "order_date": order_date,
        # Free text, never validated/resolved - just carried through so a later flyer/
        # tracking upload can match a delivery update back to this order.
        # Deduplicated, not just cleaned - a source file that lists the same Invoice No once
        # per physical unit (a 20-piece shipment sharing one invoice) is real, common data,
        # not 20 different invoices - see dedupe_refs.
        "shipment_refs": _dedupe_refs(row.get("shipment_refs")),
        "invoice_refs": _dedupe_refs(row.get("invoice_refs")),
    }
    return RowResult(row_number=row_number, ok=True, cleaned=cleaned)


@dataclass
class PendingOrderImport:
    order_source: str
    rows: list[dict]
    file_name: str = "upload.xlsx"
    created_at: float = field(default_factory=time.time)


_PENDING_ORDER_IMPORTS: dict[str, PendingOrderImport] = {}


def _prune_pending():
    cutoff = time.time() - PENDING_TTL_SECONDS
    expired = [t for t, p in _PENDING_ORDER_IMPORTS.items() if p.created_at < cutoff]
    for t in expired:
        del _PENDING_ORDER_IMPORTS[t]


def preview_order_import(
    db: Session,
    file_bytes: bytes,
    default_platform_id: int | None,
    default_ordered_by: int | None,
    default_company_id: int | None,
    order_source: str,
    file_name: str | None = None,
) -> dict:
    _prune_pending()
    rows = _read_excel_rows(file_bytes)
    caches = _build_import_caches(db)
    existing_keys = {(oid, vid) for (oid, vid) in db.query(OrderingData.order_id, OrderingData.variant_id).all()}
    seen: set[tuple[str, int]] = set()
    results: list[RowResult] = []
    for i, row in _expand_multi_code_rows(rows):
        result = _validate_row(
            row, i, default_platform_id, default_ordered_by, default_company_id, existing_keys, seen, caches
        )
        if result.cleaned:
            seen.add((result.cleaned["order_id"], result.cleaned["variant_id"]))
        results.append(result)

    valid = [r for r in results if r.ok]
    errors = [r for r in results if not r.ok and not r.duplicate]
    duplicates = [r for r in results if r.duplicate]

    token = str(uuid.uuid4())
    _PENDING_ORDER_IMPORTS[token] = PendingOrderImport(
        order_source=order_source,
        rows=[r.cleaned for r in valid],
        file_name=(file_name or "upload.xlsx")[:255],
    )

    return {
        "import_token": token,
        # Counts Valid/Error/Duplicate always add back up to - a multi-product row (see
        # _expand_multi_code_rows) turns into more than one of these, so this is no longer
        # simply "how many rows the Excel file has" - see file_row_count for that.
        "total_rows": len(valid) + len(errors) + len(duplicates),
        "file_row_count": len(rows),
        "valid_rows": len(valid),
        "error_rows": len(errors),
        "duplicate_rows": len(duplicates),
        "errors": [{"row_number": r.row_number, "errors": r.errors, "data": r.raw or {}} for r in errors],
        "duplicates": [{"row_number": r.row_number, "errors": r.errors, "data": r.raw or {}} for r in duplicates],
    }


def confirm_order_import(db: Session, import_token: str, created_by: int) -> dict:
    pending = _PENDING_ORDER_IMPORTS.get(import_token)
    if pending is None:
        raise ValueError("This import has expired or was already confirmed - please re-upload and preview again")

    status_by_name = {s.status_name: s.status_id for s in db.query(OrderStatus).all()}
    missing_statuses = [name for name in SPLIT_STATUS_NAMES.values() if name not in status_by_name]
    if missing_statuses:
        raise ValueError(f"Order status(es) {', '.join(missing_statuses)} not configured - run the seed script")

    # One batch row per confirmed upload - every order below is tagged with it, so a summary
    # can later be produced for exactly this file.
    batch = OrderImportBatch(
        file_name=pending.file_name,
        order_source=pending.order_source,
        row_count=len(pending.rows),
        uploaded_by=created_by,
    )
    db.add(batch)
    db.flush()

    # Same lookup-per-row problem as preview, but these three also CREATE on a miss - a real
    # order file has thousands of rows sharing a much smaller number of distinct GST parties/
    # platform accounts/cards (e.g. the same virtual card used on hundreds of orders), so each
    # is a read-through cache: seeded from what already exists, then updated in memory the
    # first time a new one is created this import, so row 500 with the same card label as row
    # 3 doesn't hit the database again for it.
    platform_account_cache: dict[tuple[int, str], int] = {
        (pid, ident): aid
        for pid, ident, aid in db.query(
            PlatformAccount.platform_id, PlatformAccount.account_identifier, PlatformAccount.account_id
        ).all()
    }
    billing_by_gst_cache: dict[str, int] = {
        gst_no: bpid
        for gst_no, bpid in db.query(BillingParty.gst_no, BillingParty.billing_party_id)
        .filter(BillingParty.gst_no.isnot(None))
        .all()
    }
    card_by_fingerprint_cache: dict[str, int] = {
        fp: cid for fp, cid in db.query(PaymentCard.card_fingerprint, PaymentCard.card_id).all() if fp
    }
    card_by_label_cache: dict[str, int] = {
        _norm(label): cid for label, cid in db.query(PaymentCard.card_label, PaymentCard.card_id).all() if label
    }
    new_parent_warnings = begin_new_parent_warnings()

    def cached_billing_party(gst_no: str | None, gst_name: str | None) -> int | None:
        # Only the gst_no path is cacheable - resolve_or_create_billing_party always creates a
        # fresh party when gst_no is blank (a name alone can't be reliably deduped), same as
        # before this cache existed.
        if gst_no and gst_no in billing_by_gst_cache:
            return billing_by_gst_cache[gst_no]
        bpid = resolve_or_create_billing_party(db, gst_no, gst_name, create=True)
        if gst_no and bpid is not None:
            billing_by_gst_cache[gst_no] = bpid
        return bpid

    def cached_platform_account(platform_id: int, account_raw: str | None, phone: str | None) -> int | None:
        if not account_raw:
            return None
        key = (platform_id, account_raw)
        if key in platform_account_cache:
            return platform_account_cache[key]
        aid = resolve_or_create_platform_account(db, platform_id, account_raw, phone_number=phone, create=True)
        if aid is not None:
            platform_account_cache[key] = aid
        return aid

    def cached_card(
        label: str | None, parent_card_id: int | None = None, bank_id: int | None = None, company_id: int | None = None
    ) -> int | None:
        if not label:
            return None
        stripped = label.strip()
        if _looks_like_card_number(stripped):
            fp = fingerprint_card_number(stripped.replace(" ", "").replace("-", ""))
            if fp in card_by_fingerprint_cache:
                return card_by_fingerprint_cache[fp]
            cid = resolve_or_create_card(
                db, label, parent_card_id=parent_card_id, bank_id=bank_id, company_id=company_id, create=True
            )
            if cid is not None:
                card_by_fingerprint_cache[fp] = cid
            return cid
        key = _norm(stripped)
        if key in card_by_label_cache:
            return card_by_label_cache[key]
        cid = resolve_or_create_card(
            db, label, parent_card_id=parent_card_id, bank_id=bank_id, company_id=company_id, create=True
        )
        if cid is not None:
            card_by_label_cache[key] = cid
        return cid

    inserted = 0
    months: set[str] = set()
    fifo_assumed_orders: set[str] = set()
    for row in pending.rows:
        months.add(row["order_date"].strftime("%Y-%m"))
        if row.pop("fifo_assumed"):
            fifo_assumed_orders.add(row["order_id"])
        billing_party_id_from_code = row.pop("billing_party_id_from_code")
        gst_no = row.pop("gst_no")
        gst_name = row.pop("gst_name")
        billing_party_id = (
            billing_party_id_from_code
            if billing_party_id_from_code is not None
            else cached_billing_party(gst_no, gst_name)
        )
        platform_account_id = cached_platform_account(
            row["platform_id"], row.pop("platform_account_raw"), row.pop("platform_phone_raw")
        )

        # Parent first (so a brand-new child can be linked to it), then the child - the
        # card actually used on the order is the child when one was given, else the parent.
        # The row's Bank/Company apply to whichever of the two is newly created this row;
        # a child with neither of its own inherits its parent's (see resolve_or_create_card).
        bank_id = row.pop("bank_id")
        company_id = row.pop("company_id")
        parent_card_id = cached_card(row.pop("parent_card_raw"), bank_id=bank_id, company_id=company_id)
        child_card_raw = row.pop("child_card_raw")
        if child_card_raw:
            card_id = cached_card(child_card_raw, parent_card_id=parent_card_id, bank_id=bank_id, company_id=company_id)
        else:
            card_id = parent_card_id

        # A Card order's Bank/Company are the resolved card's own (authoritative, set once
        # under Master Data > Payment Cards) rather than necessarily this row's raw values -
        # an existing card's stored bank/company always wins. Any other payment method has
        # no card to derive from, so the row's own resolved values are used directly.
        if card_id:
            card = db.get(PaymentCard, card_id)
            bank_id = card.bank_id
            company_id = card.company_id

        order_source_override = row.pop("order_source_override")
        unit_price = row.pop("unit_price")
        split_qty = row.pop("split_qty")
        row.pop("quantity")
        row.pop("total_amount")

        # One Excel line can become up to 3 OrderingData rows - one per non-zero Delivered/
        # Cancelled/Intransit split, each keeping every other column identical and only its
        # own share of quantity/amount and its own status (see UniqueConstraint("order_id",
        # "variant_id", "order_status_id"), which is exactly what allows this).
        for status_name, qty in split_qty.items():
            if qty <= 0:
                continue
            order = OrderingData(
                **row,
                billing_party_id=billing_party_id,
                platform_account_id=platform_account_id,
                card_id=card_id,
                bank_id=bank_id,
                company_id=company_id,
                order_status_id=status_by_name[status_name],
                quantity=qty,
                unit_price=unit_price,
                total_amount=unit_price * qty,
                order_source=order_source_override or pending.order_source,
                created_by=created_by,
                import_batch_id=batch.batch_id,
            )
            db.add(order)
            inserted += 1
    db.commit()
    del _PENDING_ORDER_IMPORTS[import_token]

    warnings = list(new_parent_warnings)
    if fifo_assumed_orders:
        shown = sorted(fifo_assumed_orders)[:15]
        more = len(fifo_assumed_orders) - len(shown)
        warnings.append(
            f"{len(fifo_assumed_orders)} multi-product order(s) had an uneven Delivered/Cancelled/Intransit "
            "split across their products (which one got which outcome isn't in the file) - assumed FIFO "
            "(first-listed product prioritized Delivered > Cancelled > Intransit): "
            + ", ".join(shown)
            + (f", and {more} more" if more > 0 else "")
        )

    # Which months this upload touched - lets the UI offer the monthly summary for them
    # straight away, since the report is computed live from the same table.
    return {
        "inserted": inserted,
        "skipped": 0,
        "months": sorted(months),
        "batch_id": batch.batch_id,
        "file_name": batch.file_name,
        "warnings": warnings,
    }
