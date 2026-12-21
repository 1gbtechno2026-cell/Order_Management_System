from datetime import date
from io import BytesIO

import pandas as pd
from sqlalchemy.orm import Session, contains_eager, selectinload

from app.models.funds import Bank, Company
from app.models.lookups import BillingParty, CustomerType, OrderStatus, PaymentMethod
from app.models.ordering_data import OrderingData
from app.models.payment_card import PaymentCard
from app.models.platform import OrderingPlatform, PlatformAccount
from app.models.product import Brand, ProductModel, ProductVariant
from app.services.analytics import card_breakdown, fund_balance_breakdown, monthly_fund_statement
from app.services.orders import OrderFilters, apply_filters, base_query

EXPORT_ROW_LIMIT = 100_000


def _autosize(df: pd.DataFrame, sheet) -> None:
    for i, col in enumerate(df.columns, start=1):
        width = max(12, min(40, int(df[col].astype(str).str.len().max() or 12) + 2))
        sheet.column_dimensions[sheet.cell(row=1, column=i).column_letter].width = width


def _write_excel(df: pd.DataFrame, sheet_name: str) -> bytes:
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name)
        _autosize(df, writer.sheets[sheet_name])
    buffer.seek(0)
    return buffer.read()




def export_card_spend_to_excel(db: Session, filters: OrderFilters) -> bytes:
    # card_breakdown returns Bank > Parent Card > Child Card - flattened back to rows here,
    # keeping that same order (Bank column repeated per row rather than merged cells, since
    # a plain flat sheet is easier to re-pivot in Excel than one with merged/blank cells).
    # A Parent row's own Orders/Quantity/Total already include everything charged to its
    # children - the Child rows beneath it are the breakdown of that same total, not
    # additional spend on top of it.
    banks = card_breakdown(db, filters)
    records = []
    for bank in banks:
        for parent in bank["children"]:
            records.append(
                {
                    "Bank": bank["label"],
                    "Card": parent["label"],
                    "Type": "Parent",
                    "Company": parent.get("company_name") or "",
                    "Orders": parent["order_count"],
                    "Quantity": parent["quantity"],
                    "Total Amount": parent["total_amount"],
                }
            )
            for child in parent["children"]:
                records.append(
                    {
                        "Bank": bank["label"],
                        "Card": child["label"],
                        "Type": "Child",
                        "Company": child.get("company_name") or "",
                        "Orders": child["order_count"],
                        "Quantity": child["quantity"],
                        "Total Amount": child["total_amount"],
                    }
                )
    df = pd.DataFrame(records, columns=["Bank", "Card", "Type", "Company", "Orders", "Quantity", "Total Amount"])
    return _write_excel(df, "Card Spend")


MONTHLY_SUMMARY_COLUMNS = [
    ("MONTH", "month", 14),
    ("PLATFORM", "platform", 16),
    ("GST", "gst", 34),
    ("PIN CODE", "pincode", 11),
    ("MODEL", "model", 28),
    ("COLOR", "color", 16),
    ("PER PC RATE", "rate", 13),
    ("ORDER QTY", "order_qty", 12),
    ("CANCELLED/RETURNED QTY", "cancelled_qty", 18),
    ("DELIVERED QTY", "delivered_qty", 15),
    ("INTRANSIT QTY", "intransit_qty", 15),
    ("PAYMENT MODE", "payment_mode", 15),
    ("PAYMENT BANK", "payment_bank", 15),
    ("PARENT CARD NUMBER", "parent_card_number", 24),
]


def export_monthly_summary_to_excel(
    db: Session,
    month: str | None,
    batch_id: int | None = None,
    platform_id: int | None = None,
    pincode: str | None = None,
    model_id: int | None = None,
    card_id: int | None = None,
) -> bytes:
    """The monthly pivot as a formatted sheet: yellow header row, bordered cells, frozen
    header and filters so it can be sorted/re-pivoted in Excel straight away."""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    from app.services.reports import monthly_summary

    summary = monthly_summary(db, month, batch_id, platform_id, pincode, model_id, card_id)
    df = pd.DataFrame(
        [{header: r[key] for header, key, _ in MONTHLY_SUMMARY_COLUMNS} for r in summary["rows"]],
        columns=[h for h, _, _ in MONTHLY_SUMMARY_COLUMNS],
    )

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Monthly Summary")
        sheet = writer.sheets["Monthly Summary"]

        thin = Side(style="thin", color="BFBFBF")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)
        header_fill = PatternFill("solid", fgColor="FFFF00")
        number_columns = {"PER PC RATE", "ORDER QTY", "CANCELLED QTY", "DELIVERED QTY", "INTRANSIT QTY"}

        for col_idx, (header, _key, width) in enumerate(MONTHLY_SUMMARY_COLUMNS, start=1):
            sheet.column_dimensions[get_column_letter(col_idx)].width = width
            head_cell = sheet.cell(row=1, column=col_idx)
            head_cell.font = Font(bold=True)
            head_cell.fill = header_fill
            head_cell.alignment = Alignment(horizontal="center", vertical="center")
            head_cell.border = border
            for row_idx in range(2, len(df) + 2):
                cell = sheet.cell(row=row_idx, column=col_idx)
                cell.border = border
                if header in number_columns:
                    cell.alignment = Alignment(horizontal="center")
                    cell.number_format = "#,##0.##" if header == "PER PC RATE" else "#,##0"

        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        sheet.row_dimensions[1].height = 22

    buffer.seek(0)
    return buffer.read()


def export_model_drilldown_to_excel(
    db: Session,
    month: str | None,
    batch_id: int | None = None,
    platform_id: int | None = None,
    pincode: str | None = None,
    model_id: int | None = None,
    card_id: int | None = None,
) -> bytes:
    """The Platform > B2B/B2C > Model drill-down, flattened to one row per leaf (Model) -
    Platform and Customer Type repeated on every row of theirs, same convention as the
    Monthly Summary pivot, so it still sorts/filters sensibly once it's in Excel."""
    from app.services.reports import platform_customer_model_summary

    tree = platform_customer_model_summary(db, month, batch_id, platform_id, pincode, model_id, card_id)
    rows = [
        {
            "Platform": platform["label"], "Customer Type": ctype["label"], "Model": model["label"],
            "Order Qty": model["order_qty"], "Cancelled/Returned Qty": model["cancelled_qty"],
            "Delivered Qty": model["delivered_qty"], "Intransit Qty": model["intransit_qty"],
            "Amount": model["amount"],
        }
        for platform in tree
        for ctype in platform["children"]
        for model in ctype["children"]
    ]
    return _write_excel(pd.DataFrame(rows), "Platform-B2B-B2C-Model")


def export_fund_balance_to_excel(
    db: Session,
    as_of_date: date | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    order_source: str | None = None,
) -> bytes:
    """Column set/order/wording matches the Balance Dashboard's own card table exactly
    (Card / Inward / Consumed / Refunded (Cancelled) / Utilization After Refund / Remaining
    Bal) - "Consumed" here is the gross figure before refunds (derived the same way the
    frontend does it, consumed + refunded, since it isn't stored separately); "Utilization
    After Refund" is the net figure the tree already carries as "consumed"."""
    tree = fund_balance_breakdown(db, as_of_date=as_of_date, date_from=date_from, date_to=date_to, order_source=order_source)
    rows = []
    for company in tree:
        for bank in company["children"]:
            for mode in bank["children"]:
                cards = mode.get("children") or []
                if not cards:
                    # A pooled bank (ICICI) with no (non-empty) card rows - one row for the
                    # Payment Mode itself, same column shape as every other row.
                    rows.append(
                        {
                            "Company": company["label"], "Bank": bank["label"], "Payment Mode": mode["label"],
                            "Card / User Name": "", "Inward": mode["inward"], "Consumed": mode["consumed"] + mode["refunded"],
                            "Refunded (Cancelled)": mode["refunded"], "Utilization After Refund": mode["consumed"],
                            "Remaining Bal": mode["balance"],
                        }
                    )
                else:
                    # Every other bank - one row per parent card, each independently balanced.
                    for card in cards:
                        rows.append(
                            {
                                "Company": company["label"], "Bank": bank["label"], "Payment Mode": mode["label"],
                                "Card / User Name": card["label"], "Inward": card["inward"], "Consumed": card["consumed"] + card["refunded"],
                                "Refunded (Cancelled)": card["refunded"], "Utilization After Refund": card["consumed"],
                                "Remaining Bal": card["balance"],
                            }
                        )
    return _write_excel(pd.DataFrame(rows), "Fund Balance")


def export_fund_statement_to_excel(db: Session, month: str, order_source: str | None = None) -> bytes:
    """Column wording matches the Monthly Statement tree's own figures (Opening / Inward /
    Utilization After Refund / Refunded (Cancelled) / Closing Balance) - unlike the Balance
    Dashboard export, there's no separate gross "Consumed" here since the on-screen
    Statement view doesn't show one either."""
    tree = monthly_fund_statement(db, month, order_source=order_source)
    rows = []
    for company in tree:
        for bank in company["children"]:
            for mode in bank["children"]:
                cards = mode.get("children") or []
                if not cards:
                    rows.append(
                        {
                            "Company": company["label"], "Bank": bank["label"], "Payment Mode": mode["label"],
                            "Card / User Name": "", "Opening Balance": mode["opening"], "Inward": mode["inward"],
                            "Utilization After Refund": mode["consumed"], "Refunded (Cancelled)": mode["refunded"],
                            "Closing Balance": mode["closing"],
                        }
                    )
                else:
                    for card in cards:
                        rows.append(
                            {
                                "Company": company["label"], "Bank": bank["label"], "Payment Mode": mode["label"],
                                "Card / User Name": card["label"], "Opening Balance": card["opening"], "Inward": card["inward"],
                                "Utilization After Refund": card["consumed"], "Refunded (Cancelled)": card["refunded"],
                                "Closing Balance": card["closing"],
                            }
                        )
    return _write_excel(pd.DataFrame(rows), f"Statement {month}")


def export_orders_to_excel(db: Session, filters: OrderFilters) -> bytes:
    query = base_query(db).options(
        contains_eager(OrderingData.variant).contains_eager(ProductVariant.model).contains_eager(ProductModel.brand),
        selectinload(OrderingData.platform),
        selectinload(OrderingData.customer_type),
        selectinload(OrderingData.order_status),
        selectinload(OrderingData.billing_party),
        selectinload(OrderingData.payment_method),
        selectinload(OrderingData.bank),
        selectinload(OrderingData.card).selectinload(PaymentCard.parent_card),
        selectinload(OrderingData.company),
    )
    query = apply_filters(query, filters)
    orders = query.order_by(OrderingData.order_date.desc()).limit(EXPORT_ROW_LIMIT).all()

    rows = [
        {
            "Order ID": o.order_id,
            "Order Date": o.order_date,
            "Platform": o.platform.platform_name if o.platform else "",
            "Brand": o.variant.model.brand.brand_name if o.variant else "",
            "Model": o.variant.model.model_name if o.variant else "",
            "Variant": o.variant.variant_spec if o.variant else "",
            "Color": o.variant.color if o.variant else "",
            "Customer Type": o.customer_type.customer_type if o.customer_type else "",
            "Quantity": o.quantity,
            "Unit Price": float(o.unit_price),
            "Total Amount": float(o.total_amount),
            "Pincode": o.pincode or "",
            "GST Name": o.billing_party.gst_name if o.billing_party else "",
            "GST No": o.billing_party.gst_no if o.billing_party else "",
            "Payment Method": o.payment_method.method_name if o.payment_method else "",
            # Which Company/Bank/Card this order's payment actually drew from - the same
            # fields Fund Balance reconciles against (see analytics.py::fund_balance_breakdown).
            # "Card" is the exact card used (parent or child); Monthly Summary shows the
            # PARENT it rolls up to instead - this is the per-order, not-rolled-up view.
            # "Parent Card" / "Child Card" mirror the bulk-upload template's own two columns,
            # so a card correctly looks blank-Child when the order used a Parent Card directly.
            "Company": o.company.company_name if o.company else "",
            "Bank": o.bank.bank_name if o.bank else "",
            "Card": o.card.card_label if o.card else "",
            "Parent Card": (o.card.parent_card_label or o.card.card_label) if o.card else "",
            "Child Card": (o.card.card_label if o.card and o.card.parent_card_id else ""),
            "Status": o.order_status.status_name if o.order_status else "",
            "Source": o.order_source,
            # One token per physical unit, space-separated - filled in by the order import
            # and/or accumulated by a later Flyer/Tracking Update upload (see
            # excel_flyer_import.py::confirm_flyer_import).
            "Tracking ID(s)": o.shipment_refs or "",
            "Invoice No(s)": o.invoice_refs or "",
            "Remarks": o.remarks or "",
        }
        for o in orders
    ]

    return _write_orders_with_pivot(pd.DataFrame(rows))


def _write_orders_with_pivot(df: pd.DataFrame) -> bytes:
    """The flat "Orders" sheet plus a "Pivot Summary" sheet built from the same rows - Brand/
    Model down the side, one column per Platform for Quantity and one per Platform for Total
    Amount, with a Grand Total row and column - the cross-tab an analyst would otherwise build
    by hand from this same export via Excel's own Insert > PivotTable. Flattened to a plain
    single-header-row sheet (same shape as every other exported sheet, e.g. Monthly Summary)
    rather than a multi-row Excel pivot header, which is fragile to lay out and style.
    """
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Orders")
        _autosize(df, writer.sheets["Orders"])

        # Built (and the "with" block left to run to completion either way) rather than
        # returned early on an empty result - returning from inside this block skips
        # ExcelWriter's own __exit__, which is what actually flushes the workbook to the
        # buffer, and silently produced a 0-byte, unopenable file for any filter matching
        # zero rows.
        if not df.empty:
            pivot = pd.pivot_table(
                df,
                index=["Brand", "Model"],
                columns="Platform",
                values=["Quantity", "Total Amount"],
                aggfunc="sum",
                fill_value=0,
                margins=True,
                margins_name="Grand Total",
            )
            pivot.columns = [f"{value} - {platform}" for value, platform in pivot.columns]
            pivot = pivot.reset_index()

            pivot.to_excel(writer, index=False, sheet_name="Pivot Summary")
            sheet = writer.sheets["Pivot Summary"]

            thin = Side(style="thin", color="BFBFBF")
            border = Border(left=thin, right=thin, top=thin, bottom=thin)
            header_fill = PatternFill("solid", fgColor="FFFF00")
            amount_columns = {c for c in pivot.columns if c.startswith("Total Amount")}
            qty_columns = {c for c in pivot.columns if c.startswith("Quantity")}

            for col_idx, col_name in enumerate(pivot.columns, start=1):
                sheet.column_dimensions[get_column_letter(col_idx)].width = 12 if col_name in ("Brand", "Model") else 16
                head_cell = sheet.cell(row=1, column=col_idx)
                head_cell.font = Font(bold=True)
                head_cell.fill = header_fill
                head_cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                head_cell.border = border
                for row_idx in range(2, len(pivot) + 2):
                    cell = sheet.cell(row=row_idx, column=col_idx)
                    cell.border = border
                    if col_name in qty_columns:
                        cell.number_format = "#,##0"
                        cell.alignment = Alignment(horizontal="right")
                    elif col_name in amount_columns:
                        cell.number_format = "#,##0.00"
                        cell.alignment = Alignment(horizontal="right")

            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
            sheet.row_dimensions[1].height = 30

    buffer.seek(0)
    return buffer.read()


def _details(*parts: tuple[str, str]) -> str:
    """Joins non-empty "Label: value" pairs with "; " - e.g. a Model's brand/code/OS/type all
    fold into one Details cell, the same way one order row already carries many facts."""
    return "; ".join(f"{label}: {value}" for label, value in parts if value)


def export_all_master_data_to_excel(db: Session) -> bytes:
    """Every Master Data table's rows, stacked into ONE sheet - same shape as the order file
    you upload (every row in one place, not spread across separate sheets per concept), with
    a "Category" column at the front so it's still easy to sort/filter by table in Excel.
    Every row is included (active and disabled), so this also doubles as a full record of
    anything that's been disabled and why it's still on file. Payment Cards deliberately
    excludes the encrypted number - only what's already shown on that screen (label, last 5,
    bank, company, parent/child) - an export is a copy that leaves the app's audited /reveal
    endpoint behind, so it must never carry more than the UI itself does.
    """
    rows: list[dict] = []

    def add(category: str, id_: int, name: str, details: str, active: bool) -> None:
        rows.append({"Category": category, "ID": id_, "Name": name, "Details": details, "Active": active})

    for p in db.query(OrderingPlatform).order_by(OrderingPlatform.platform_name).all():
        add("Platform", p.platform_id, p.platform_name, "", p.status)

    accounts = (
        db.query(PlatformAccount)
        .join(OrderingPlatform, PlatformAccount.platform_id == OrderingPlatform.platform_id)
        .order_by(OrderingPlatform.platform_name, PlatformAccount.account_identifier)
        .all()
    )
    for a in accounts:
        add(
            "Platform Account", a.account_id, a.account_identifier,
            _details(
                ("Platform", a.platform.platform_name), ("Phone", a.phone_number),
                ("Parent Email", a.parent_email), ("Label", a.label),
            ),
            a.status,
        )

    for b in db.query(Brand).order_by(Brand.brand_name).all():
        add("Brand", b.brand_id, b.brand_name, "", b.status)

    models = (
        db.query(ProductModel).join(Brand, ProductModel.brand_id == Brand.brand_id)
        .order_by(Brand.brand_name, ProductModel.model_name).all()
    )
    for m in models:
        add(
            "Model", m.model_id, m.model_name,
            _details(
                ("Brand", m.brand.brand_name), ("Model Code", m.model_code), ("OS", m.os),
                ("Product Type", m.product_type),
            ),
            m.status,
        )

    variants = (
        db.query(ProductVariant)
        .join(ProductModel, ProductVariant.model_id == ProductModel.model_id)
        .join(Brand, ProductModel.brand_id == Brand.brand_id)
        .order_by(Brand.brand_name, ProductModel.model_name, ProductVariant.variant_spec, ProductVariant.color)
        .all()
    )
    for v in variants:
        add(
            "Variant", v.variant_id, f"{v.variant_spec} / {v.color}",
            _details(("Brand", v.model.brand.brand_name), ("Model", v.model.model_name), ("Code (SKU)", v.sku)),
            v.status,
        )

    for c in db.query(CustomerType).order_by(CustomerType.customer_type).all():
        add("Customer Type", c.customer_type_id, c.customer_type, "", c.status)

    for p in db.query(BillingParty).order_by(BillingParty.gst_name).all():
        add(
            "Billing Party", p.billing_party_id, p.gst_name,
            _details(
                ("GST No", p.gst_no), ("GST Code", p.billing_code), ("Pincode", p.pincode),
                ("State", p.state), ("City", p.city),
            ),
            p.status,
        )

    for m in db.query(PaymentMethod).order_by(PaymentMethod.method_name).all():
        add("Payment Method", m.payment_method_id, m.method_name, "", m.status)

    for c in db.query(PaymentCard).order_by(PaymentCard.card_label).all():
        add(
            "Payment Card", c.card_id, c.card_label or "",
            _details(
                ("Last 5", c.card_last5), ("Cardholder", c.cardholder_name), ("Bank", c.bank_name),
                ("Company", c.company_name), ("Type", "Child" if c.parent_card_id else "Parent"),
                ("Parent Card", c.parent_card_label),
            ),
            c.status,
        )

    for s in db.query(OrderStatus).order_by(OrderStatus.sort_order.nulls_last(), OrderStatus.status_name).all():
        add("Order Status", s.status_id, s.status_name, _details(("Sort Order", s.sort_order)), s.status)

    for c in db.query(Company).order_by(Company.company_name).all():
        add("Company", c.company_id, c.company_name, _details(("GST No", c.gst_no)), c.status)

    for b in db.query(Bank).order_by(Bank.bank_name).all():
        add("Bank", b.bank_id, b.bank_name, "", b.status)

    return _write_excel(pd.DataFrame(rows), "Master Data")
