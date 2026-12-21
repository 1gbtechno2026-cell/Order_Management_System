"""Monthly summary ("pivot") report - one row per distinct combination of month, platform,
GST party, pincode, product, rate, payment mode/bank and parent card number, with the order /
cancelled / delivered / in-transit quantities summed for that combination.

Computed on demand with a single grouped SQL query straight off the live order table
(ordering_data - the one the Import Excel screen writes to), so a summary is always current
the instant an upload is confirmed: there is nothing to pre-build or refresh.

Quantity buckets add back up to Order Qty:
    Delivered   - the order's full quantity once Status is "Delivered", OR, while Status is
                  "Partially Delivered", however many individual units a flyer/tracking
                  upload has actually confirmed so far (see order_delivery_unit) - not the
                  whole quantity. A flyer upload very often only confirms part of a
                  multi-piece order in one file, so this can under-count on purpose until a
                  later flyer confirms the rest.
    Cancelled   - by the order's status, Cancelled OR Returned (REFUNDED_STATUSES) - the
                  same two statuses Fund Balance treats as "the business gets the payment
                  back", so a Returned order doesn't read as still "in transit" here either.
    In Transit  - Order - Cancelled - Delivered, i.e. everything else (Placed, Confirmed,
                  ONP, the not-yet-confirmed remainder of a Partially Delivered order, ...)
                  - the same formula as the Ordering team's sheet.
"""

import calendar
from datetime import date

from sqlalchemy import case, extract, func
from sqlalchemy.orm import Session, aliased

from app.models.funds import Bank
from app.models.import_batch import OrderImportBatch
from app.models.lookups import BillingParty, CustomerType, OrderStatus, PaymentMethod
from app.models.ordering_data import OrderingData
from app.models.payment_card import PaymentCard
from app.models.user import User
from app.models.platform import OrderingPlatform
from app.models.product import Brand, ProductModel, ProductVariant
from app.services.analytics import REFUNDED_STATUSES
from app.services.orders import delivered_qty_expr

NA = "NA"


def _month_bounds(month: str) -> tuple[date, date]:
    """'2026-09' -> (2026-09-01, 2026-10-01): a half-open range, so month-end dates and
    year rollover need no special-casing."""
    try:
        year_s, month_s = month.split("-")
        year, mon = int(year_s), int(month_s)
        start = date(year, mon, 1)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"month must look like 2026-09, got '{month}'") from exc
    end = date(year + 1, 1, 1) if mon == 12 else date(year, mon + 1, 1)
    return start, end


def _product_label(brand: str | None, model: str | None, spec: str | None) -> str:
    """e.g. 'Poco' + 'C85x' + '4/64' -> 'Poco C85x 4/64'. The brand is skipped when the model
    name already starts with it, so 'Galaxy S26' under 'Samsung' isn't printed twice."""
    parts = []
    if brand and not (model or "").lower().startswith(brand.lower()):
        parts.append(brand)
    if model:
        parts.append(model.strip())
    if spec:
        parts.append(spec.strip())
    return " ".join(parts)


def _masked_card(last5: str | None, label: str | None) -> str:
    """'XXXX XXXX XXX 12345' for a card with an identified last-5 (whether from a real stored
    number or a partially-masked entry - see resolve_or_create_card); the text label for a
    card that only ever had a plain label (e.g. 'DASH CURRENT'); 'NA' when the order has no
    card at all."""
    if last5:
        return f"XXXX XXXX XXX {last5}"
    return label.strip().upper() if label else NA


def list_months_with_orders(db: Session) -> list[dict]:
    """Every year-month that actually has orders, newest first - feeds the month picker so
    it only ever offers months that will produce a summary."""
    year = extract("year", OrderingData.order_date)
    month = extract("month", OrderingData.order_date)
    rows = db.query(year, month).group_by(year, month).order_by(year.desc(), month.desc()).all()
    return [
        {"month": f"{int(y):04d}-{int(m):02d}", "label": f"{calendar.month_name[int(m)]} {int(y)}"}
        for y, m in rows
    ]


def list_recent_uploads(db: Session, limit: int = 30) -> list[dict]:
    """The most recent confirmed order uploads, newest first - feeds the "Upload file" picker."""
    rows = (
        db.query(OrderImportBatch, User.name)
        .outerjoin(User, OrderImportBatch.uploaded_by == User.user_id)
        .order_by(OrderImportBatch.uploaded_at.desc(), OrderImportBatch.batch_id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "batch_id": b.batch_id,
            "file_name": b.file_name,
            "row_count": b.row_count,
            "uploaded_at": b.uploaded_at.isoformat(),
            "uploaded_by": name,
        }
        for b, name in rows
    ]


def get_upload(db: Session, batch_id: int) -> OrderImportBatch:
    batch = db.get(OrderImportBatch, batch_id)
    if batch is None:
        raise ValueError(f"No upload with id {batch_id}")
    return batch


def platform_summary(
    db: Session,
    month: str | None = None,
    batch_id: int | None = None,
    platform_id: int | None = None,
    pincode_filter: str | None = None,
    model_id: int | None = None,
    card_id: int | None = None,
) -> list[dict]:
    """One row per platform - Order/Cancelled/Delivered/In Transit quantity plus revenue -
    same filters as monthly_summary() (combinable), so switching between the detailed pivot
    and this rollup never requires re-picking Month/Upload/Platform/Pincode/Model/Card.
    Platforms with zero matching orders are simply absent (there is nothing to sum)."""
    platform = OrderingPlatform.platform_name

    def qty_where_in(status_names):
        return func.coalesce(
            func.sum(case((OrderStatus.status_name.in_(status_names), OrderingData.quantity), else_=0)), 0
        )

    query = (
        db.query(
            platform,
            func.sum(OrderingData.quantity),
            qty_where_in(REFUNDED_STATUSES),
            delivered_qty_expr(),
            func.coalesce(func.sum(OrderingData.total_amount), 0),
        )
        .select_from(OrderingData)
        .join(OrderingPlatform, OrderingData.platform_id == OrderingPlatform.platform_id)
        .join(OrderStatus, OrderingData.order_status_id == OrderStatus.status_id)
    )
    if model_id is not None:
        query = query.join(ProductVariant, OrderingData.variant_id == ProductVariant.variant_id).join(
            ProductModel, ProductVariant.model_id == ProductModel.model_id
        )
    if month:
        start, end = _month_bounds(month)
        query = query.filter(OrderingData.order_date >= start, OrderingData.order_date < end)
    if batch_id is not None:
        query = query.filter(OrderingData.import_batch_id == batch_id)
    if platform_id is not None:
        query = query.filter(OrderingData.platform_id == platform_id)
    if pincode_filter:
        query = query.filter(OrderingData.pincode == pincode_filter)
    if model_id is not None:
        query = query.filter(ProductModel.model_id == model_id)
    if card_id is not None:
        query = query.filter(OrderingData.card_id == card_id)

    raw = query.group_by(platform).order_by(func.sum(OrderingData.quantity).desc()).all()

    rows = []
    for plat, ordered, cancelled, delivered, amount in raw:
        ordered, cancelled, delivered = int(ordered or 0), int(cancelled), int(delivered)
        rows.append(
            {
                "platform": (plat or "").upper(),
                "order_qty": ordered,
                "cancelled_qty": cancelled,
                "delivered_qty": delivered,
                "intransit_qty": ordered - cancelled - delivered,
                "amount": float(amount),
            }
        )
    return rows


def platform_customer_model_summary(
    db: Session,
    month: str | None = None,
    batch_id: int | None = None,
    platform_id: int | None = None,
    pincode_filter: str | None = None,
    model_id: int | None = None,
    card_id: int | None = None,
) -> list[dict]:
    """Platform > Customer Type (B2B/B2C) > Model drill-down - the same Order/Cancelled-
    Returned/Delivered/In Transit/Amount metrics as platform_summary(), broken out one level
    by who bought it (B2B/B2C) and a further level by what they bought. Same filters as
    monthly_summary()/platform_summary() (combinable), and each parent node's own totals are
    just its children summed, so a platform's and a B2B/B2C bucket's numbers always agree
    with what's underneath them."""
    platform = OrderingPlatform.platform_name
    customer_type = func.coalesce(CustomerType.customer_type, "N/A")

    def qty_where_in(status_names):
        return func.coalesce(
            func.sum(case((OrderStatus.status_name.in_(status_names), OrderingData.quantity), else_=0)), 0
        )

    query = (
        db.query(
            platform, customer_type, Brand.brand_name, ProductModel.model_name,
            func.sum(OrderingData.quantity),
            qty_where_in(REFUNDED_STATUSES),
            delivered_qty_expr(),
            func.coalesce(func.sum(OrderingData.total_amount), 0),
        )
        .select_from(OrderingData)
        .join(OrderingPlatform, OrderingData.platform_id == OrderingPlatform.platform_id)
        .join(ProductVariant, OrderingData.variant_id == ProductVariant.variant_id)
        .join(ProductModel, ProductVariant.model_id == ProductModel.model_id)
        .join(Brand, ProductModel.brand_id == Brand.brand_id)
        .join(OrderStatus, OrderingData.order_status_id == OrderStatus.status_id)
        .outerjoin(CustomerType, OrderingData.customer_type_id == CustomerType.customer_type_id)
    )
    if month:
        start, end = _month_bounds(month)
        query = query.filter(OrderingData.order_date >= start, OrderingData.order_date < end)
    if batch_id is not None:
        query = query.filter(OrderingData.import_batch_id == batch_id)
    if platform_id is not None:
        query = query.filter(OrderingData.platform_id == platform_id)
    if pincode_filter:
        query = query.filter(OrderingData.pincode == pincode_filter)
    if model_id is not None:
        query = query.filter(ProductModel.model_id == model_id)
    if card_id is not None:
        query = query.filter(OrderingData.card_id == card_id)

    raw = (
        query.group_by(platform, customer_type, Brand.brand_name, ProductModel.model_name)
        .order_by(platform, customer_type, func.sum(OrderingData.quantity).desc())
        .all()
    )

    def _empty_totals(label: str) -> dict:
        return {"label": label, "order_qty": 0, "cancelled_qty": 0, "delivered_qty": 0, "intransit_qty": 0, "amount": 0.0}

    def _add(node: dict, ordered: int, cancelled: int, delivered: int, amount: float) -> None:
        node["order_qty"] += ordered
        node["cancelled_qty"] += cancelled
        node["delivered_qty"] += delivered
        node["intransit_qty"] += ordered - cancelled - delivered
        node["amount"] += amount

    platforms: dict[str, dict] = {}
    for plat, ctype, brand, model, ordered, cancelled, delivered, amount in raw:
        ordered, cancelled, delivered, amount = int(ordered or 0), int(cancelled), int(delivered), float(amount)
        plat_label = (plat or "").upper()
        plat_node = platforms.setdefault(plat_label, {**_empty_totals(plat_label), "children": {}})
        ctype_node = plat_node["children"].setdefault(ctype, {**_empty_totals(ctype), "children": []})
        ctype_node["children"].append(
            {**_empty_totals(_product_label(brand, model, None)), "order_qty": ordered, "cancelled_qty": cancelled,
             "delivered_qty": delivered, "intransit_qty": ordered - cancelled - delivered, "amount": amount}
        )
        _add(plat_node, ordered, cancelled, delivered, amount)
        _add(ctype_node, ordered, cancelled, delivered, amount)

    result = []
    for plat_node in sorted(platforms.values(), key=lambda n: -n["order_qty"]):
        plat_node["children"] = sorted(plat_node["children"].values(), key=lambda n: -n["order_qty"])
        result.append(plat_node)
    return result


def monthly_summary(
    db: Session,
    month: str | None = None,
    batch_id: int | None = None,
    platform_id: int | None = None,
    pincode_filter: str | None = None,
    model_id: int | None = None,
    card_id: int | None = None,
) -> dict:
    """`month` is 'YYYY-MM'; None means every month. `batch_id` limits the summary to the
    orders from one uploaded file (combinable with `month`). `platform_id`/`pincode`/
    `model_id`/`card_id` narrow it further, same as the Dashboard's filters - all combinable
    with each other and with `month`/`batch_id`. `card_id` matches the exact card an order
    was paid with - a parent card's own filter does not also pull in its children's orders,
    same as every other filter here being an exact match, not a rollup. Returns
    {"rows": [...], "totals": {...}}."""
    ParentCard = aliased(PaymentCard)
    CardUsed = aliased(PaymentCard)

    year = extract("year", OrderingData.order_date)
    mon = extract("month", OrderingData.order_date)
    platform = OrderingPlatform.platform_name
    gst = func.coalesce(BillingParty.gst_name, NA)
    pincode = func.coalesce(OrderingData.pincode, "")
    color = ProductVariant.color
    rate = OrderingData.unit_price
    pay_mode = func.coalesce(PaymentMethod.method_name, NA)
    bank = func.coalesce(Bank.bank_name, NA)
    # The card an order was paid with may be a child (virtual) card - the report wants the
    # parent it hangs off, so fall back to the card itself when it has no parent. Only the
    # last 5 digits / label are ever read here - the full number stays encrypted.
    has_parent = ParentCard.card_id.isnot(None)
    card_last5 = case((has_parent, ParentCard.card_last5), else_=CardUsed.card_last5)
    card_label = case((has_parent, ParentCard.card_label), else_=CardUsed.card_label)

    def qty_where_in(status_names):
        return func.coalesce(
            func.sum(case((OrderStatus.status_name.in_(status_names), OrderingData.quantity), else_=0)), 0
        )

    delivered_expr = delivered_qty_expr()

    query = (
        db.query(
            year, mon, platform, gst, pincode,
            Brand.brand_name, ProductModel.model_name, ProductVariant.variant_spec, color, rate,
            pay_mode, bank, card_last5, card_label,
            func.sum(OrderingData.quantity),
            qty_where_in(REFUNDED_STATUSES),
            delivered_expr,
        )
        .select_from(OrderingData)
        .join(OrderingPlatform, OrderingData.platform_id == OrderingPlatform.platform_id)
        .join(ProductVariant, OrderingData.variant_id == ProductVariant.variant_id)
        .join(ProductModel, ProductVariant.model_id == ProductModel.model_id)
        .join(Brand, ProductModel.brand_id == Brand.brand_id)
        .join(OrderStatus, OrderingData.order_status_id == OrderStatus.status_id)
        .outerjoin(BillingParty, OrderingData.billing_party_id == BillingParty.billing_party_id)
        .outerjoin(PaymentMethod, OrderingData.payment_method_id == PaymentMethod.payment_method_id)
        .outerjoin(Bank, OrderingData.bank_id == Bank.bank_id)
        .outerjoin(CardUsed, OrderingData.card_id == CardUsed.card_id)
        .outerjoin(ParentCard, CardUsed.parent_card_id == ParentCard.card_id)
    )
    if month:
        start, end = _month_bounds(month)
        query = query.filter(OrderingData.order_date >= start, OrderingData.order_date < end)
    if batch_id is not None:
        query = query.filter(OrderingData.import_batch_id == batch_id)
    if platform_id is not None:
        query = query.filter(OrderingData.platform_id == platform_id)
    if pincode_filter:
        query = query.filter(OrderingData.pincode == pincode_filter)
    if model_id is not None:
        query = query.filter(ProductModel.model_id == model_id)
    if card_id is not None:
        query = query.filter(OrderingData.card_id == card_id)

    raw = (
        query.group_by(
            year, mon, platform, gst, pincode,
            Brand.brand_name, ProductModel.model_name, ProductVariant.variant_spec, color, rate,
            pay_mode, bank, card_last5, card_label,
        )
        .order_by(year, mon, platform, gst, Brand.brand_name, ProductModel.model_name, ProductVariant.variant_spec, color)
        .all()
    )

    multi_year = len({int(r[0]) for r in raw}) > 1
    rows = []
    totals = {"order_qty": 0, "cancelled_qty": 0, "delivered_qty": 0, "intransit_qty": 0}
    for (y, m, plat, g, pin, brand, model, spec, col, rt, mode, bnk, last5, label, ordered, cancelled, delivered) in raw:
        ordered, cancelled, delivered = int(ordered or 0), int(cancelled), int(delivered)
        intransit = ordered - cancelled - delivered
        month_name = calendar.month_name[int(m)].upper()
        rows.append(
            {
                "month": f"{month_name} {int(y)}" if multi_year else month_name,
                "platform": (plat or "").upper(),
                "gst": g.upper(),
                "pincode": pin,
                "model": _product_label(brand, model, spec),
                "color": col,
                "rate": float(rt),
                "order_qty": ordered,
                "cancelled_qty": cancelled,
                "delivered_qty": delivered,
                "intransit_qty": intransit,
                "payment_mode": mode.upper(),
                "payment_bank": bnk.upper(),
                "parent_card_number": _masked_card(last5, label),
            }
        )
        totals["order_qty"] += ordered
        totals["cancelled_qty"] += cancelled
        totals["delivered_qty"] += delivered
        totals["intransit_qty"] += intransit

    by_platform = platform_summary(db, month, batch_id, platform_id, pincode_filter, model_id, card_id)
    by_model = platform_customer_model_summary(db, month, batch_id, platform_id, pincode_filter, model_id, card_id)
    return {"rows": rows, "totals": totals, "by_platform": by_platform, "by_model": by_model}
