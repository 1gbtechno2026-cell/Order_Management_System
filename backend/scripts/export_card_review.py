"""One-off export: every parent and child card, plus every order, in the upload column layout.

Card numbers are never written. Last 5, Card ID, and Order ID are what separate two cards
that share a label.
"""

from collections import defaultdict
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.fonts import DEFAULT_FONT
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy.orm import aliased

from app.database import SessionLocal
from app.models.funds import Bank, Company
from app.models.lookups import BillingParty, CustomerType, OrderStatus, PaymentMethod
from app.models.ordering_data import OrderingData
from app.models.payment_card import PaymentCard
from app.models.platform import OrderingPlatform, PlatformAccount
from app.models.product import ProductVariant
from app.models.user import User

DEFAULT_FONT.name = "Arial"
DEFAULT_FONT.sz = 10

OUT = r"c:\Users\Manjeet_Singh\Desktop\ordermanagent\Parent_and_Child_Cards_fresh.xlsx"

THIN = Border(
    left=Side(style="thin", color="D9D9D9"),
    right=Side(style="thin", color="D9D9D9"),
    top=Side(style="thin", color="D9D9D9"),
    bottom=Side(style="thin", color="D9D9D9"),
)
HEADER_FONT = Font(name="Arial", bold=True, color="FFFFFF", size=10)
HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
ID_FILL = PatternFill("solid", fgColor="0F6E6E")
EDIT_FILL = PatternFill("solid", fgColor="FFFF00")
EDIT_FONT = Font(name="Arial", bold=True, color="000000", size=10)
SECTION_FONT = Font(name="Arial", bold=True, size=14, color="1F4E79")
LABEL_FONT = Font(name="Arial", bold=True, size=10)
BODY_FONT = Font(name="Arial", size=10)
BLUE_FONT = Font(name="Arial", size=10, color="0000FF")
WRAP = Alignment(wrap_text=True, vertical="center")
HEADER_ALIGN = Alignment(wrap_text=True, vertical="center", horizontal="center")


def _s(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _header(ws, titles, fills):
    ws.append(titles)
    for col, fill in enumerate(fills, start=1):
        cell = ws.cell(1, col)
        cell.font = EDIT_FONT if fill == EDIT_FILL else HEADER_FONT
        cell.fill = fill
        cell.alignment = HEADER_ALIGN
        cell.border = THIN
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(titles))}1"
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_setup.paperSize = ws.PAPERSIZE_TABLOID
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.oddHeader.left.text = "Parent and child cards"
    ws.oddFooter.left.text = "Exported 2 November 2026. Full card numbers are not in this file."
    ws.oddFooter.right.text = "Page &P of &N"


def _widths(ws, widths):
    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width


def _comment(ws, col, text):
    ws.cell(1, col).comment = Comment(text, "Order management")


def main():
    db = SessionLocal()
    Parent = aliased(PaymentCard)
    CardCompany = aliased(Company)
    CardBank = aliased(Bank)

    order_query = (
        db.query(
            OrderingData.order_id,
            OrderingData.order_date,
            OrderingPlatform.platform_name,
            ProductVariant.sku,
            OrderingData.quantity,
            OrderingData.total_amount,
            BillingParty.gst_name,
            BillingParty.gst_no,
            OrderingData.pincode,
            PaymentMethod.method_name,
            OrderStatus.status_name,
            User.name,
            CustomerType.customer_type,
            PlatformAccount.account_identifier,
            PlatformAccount.phone_number,
            Company.company_name,
            Bank.bank_name,
            PaymentCard.card_id,
            PaymentCard.card_label,
            PaymentCard.card_last5,
            PaymentCard.cardholder_name,
            PaymentCard.parent_card_id,
            Parent.card_id,
            Parent.card_label,
            CardCompany.company_name,
            CardBank.bank_name,
            OrderingData.shipment_refs,
            OrderingData.invoice_refs,
        )
        .join(OrderingPlatform, OrderingData.platform_id == OrderingPlatform.platform_id)
        .join(ProductVariant, OrderingData.variant_id == ProductVariant.variant_id)
        .join(OrderStatus, OrderingData.order_status_id == OrderStatus.status_id)
        .join(User, OrderingData.ordered_by == User.user_id)
        .outerjoin(CustomerType, OrderingData.customer_type_id == CustomerType.customer_type_id)
        .outerjoin(BillingParty, OrderingData.billing_party_id == BillingParty.billing_party_id)
        .outerjoin(PaymentMethod, OrderingData.payment_method_id == PaymentMethod.payment_method_id)
        .outerjoin(PlatformAccount, OrderingData.platform_account_id == PlatformAccount.account_id)
        .outerjoin(Company, OrderingData.company_id == Company.company_id)
        .outerjoin(Bank, OrderingData.bank_id == Bank.bank_id)
        .outerjoin(PaymentCard, OrderingData.card_id == PaymentCard.card_id)
        .outerjoin(Parent, PaymentCard.parent_card_id == Parent.card_id)
        .outerjoin(CardCompany, PaymentCard.company_id == CardCompany.company_id)
        .outerjoin(CardBank, PaymentCard.bank_id == CardBank.bank_id)
        .order_by(OrderingData.order_date, OrderingData.order_id, ProductVariant.sku)
    )

    orders_by_card = defaultdict(set)
    order_rows = []
    for row in order_query.yield_per(2000):
        (
            order_id, order_date, platform, sku, qty, amount, gst_name, gst_no, pin,
            method, status, order_by, ordering_method, platform_id, platform_phone,
            company, bank, card_id, card_label, last5, holder, parent_id, parent_card_id,
            parent_label, card_company, card_bank, shipments, invoices,
        ) = row
        if parent_id:
            parent_col = parent_label
            child_col = card_label
            card_type = "Child"
        else:
            parent_col = card_label
            child_col = None
            card_type = "Parent"
        if card_id is not None:
            orders_by_card[card_id].add(order_id)
        order_rows.append((
            order_id,
            order_date,
            platform,
            sku,
            qty,
            float(amount) if amount is not None else None,
            _s(gst_name),
            _s(gst_no),
            _s(pin),
            method,
            status,
            order_by,
            ordering_method,
            _s(platform_id),
            _s(platform_phone),
            company,
            bank,
            parent_col,
            child_col,
            _s(shipments),
            _s(invoices),
            card_id,
            _s(last5),
            _s(holder),
            card_type if card_id else None,
            parent_card_id,
            card_company,
            card_bank,
        ))

    card_query = (
        db.query(
            PaymentCard.card_id,
            PaymentCard.card_label,
            PaymentCard.cardholder_name,
            PaymentCard.card_last5,
            PaymentCard.parent_card_id,
            Parent.card_label,
            Company.company_name,
            Bank.bank_name,
        )
        .outerjoin(Parent, PaymentCard.parent_card_id == Parent.card_id)
        .outerjoin(Company, PaymentCard.company_id == Company.company_id)
        .outerjoin(Bank, PaymentCard.bank_id == Bank.bank_id)
    )
    cards = []
    last5_counts = defaultdict(int)
    for card_id, label, holder, last5, parent_id, parent_label, company, bank in card_query:
        last5_text = _s(last5)
        if last5_text:
            last5_counts[last5_text] += 1
        cards.append({
            "card_id": card_id,
            "label": label,
            "holder": _s(holder),
            "last5": last5_text,
            "parent_id": parent_id,
            "parent_label": parent_label,
            "company": company,
            "bank": bank,
            "type": "Child" if parent_id else "Parent",
        })

    companies = [name for (name,) in db.query(Company.company_name).order_by(Company.company_name).all()]
    banks = [name for (name,) in db.query(Bank.bank_name).order_by(Bank.bank_name).all()]
    db.close()

    for card in cards:
        card["same_last5"] = last5_counts.get(card["last5"], 0) if card["last5"] else 1
        card["order_ids"] = sorted(orders_by_card.get(card["card_id"], set()))

    def family_key(card):
        family = (card["parent_label"] or card["label"] or "").lower()
        return (
            card["bank"] or "",
            card["company"] or "",
            family,
            0 if card["type"] == "Parent" else 1,
            (card["label"] or "").lower(),
            card["card_id"],
        )

    cards.sort(key=family_key)
    no_last5 = [c for c in cards if not c["last5"]]

    same_of_card = {c["card_id"]: c["same_last5"] for c in cards}

    wb = Workbook()

    # --- Orders: the order-upload columns, then the identity columns, then blank correction columns ---
    ws = wb.active
    ws.title = "Orders"
    order_headers = [
        "Order ID", "Order Date", "Platform", "Model Code", "Quantity", "Amount",
        "GST Name", "GST No", "Pin Code", "Payment Method", "Status", "Order By",
        "Ordering Method", "Platform ID", "Platform Numbers", "Company", "Bank",
        "Parent Card / Login ID", "Child Card", "Shipment IDs", "Invoice Nos",
        "Card ID", "Card Last 5", "Cardholder Name", "Card Type", "Parent Card ID",
        "Card Company", "Card Bank", "Same Last 5 Count",
        "Correct Company", "Correct Bank", "Correct Parent Card / Login ID", "Correct Child Card",
    ]
    order_fills = [HEADER_FILL] * 21 + [ID_FILL] * 8 + [EDIT_FILL] * 4
    _header(ws, order_headers, order_fills)
    _widths(ws, [
        22, 14, 16, 14, 12, 14, 36, 20, 12, 18, 14, 18, 16, 22, 16, 36, 16,
        28, 24, 28, 28, 12, 14, 22, 12, 16, 36, 16, 18, 36, 16, 32, 24,
    ])
    _comment(ws, 22, "Unique id of the card this order is linked to. Two cards can share a last 5. Do not change this.")
    _comment(ws, 23, "Last 5 digits only. Stored as text so a leading zero is kept. The full card number is not in this file.")
    _comment(ws, 29, "How many different cards share this last 5. More than 1 means look at the Same Last 5 sheet before changing anything.")
    _comment(ws, 30, "Fill this in only when the company on this order is wrong. Leave it blank when the company is already correct.")
    _comment(ws, 32, "Fill this in only when the parent card or login id on this order is wrong. Leave Order ID and Card ID as they are.")

    for item in order_rows:
        card_id = item[21]
        same = same_of_card.get(card_id, 1) if card_id else None
        ws.append(item + (same, None, None, None, None))

    last_order_row = ws.max_row
    for row in ws.iter_rows(min_row=2, max_row=last_order_row, min_col=2, max_col=2):
        row[0].number_format = "YYYY-MM-DD"
    for row in ws.iter_rows(min_row=2, max_row=last_order_row, min_col=6, max_col=6):
        row[0].number_format = "#,##0.00"
    for row in ws.iter_rows(min_row=2, max_row=last_order_row, min_col=23, max_col=23):
        row[0].number_format = "@"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(order_headers))}{last_order_row}"
    ws.auto_filter.add_sort_condition("A2:A2")
    red_fill = PatternFill("solid", fgColor="F4C7C3")
    ws.conditional_formatting.add(
        f"A2:AG{last_order_row}",
        FormulaRule(formula=["$AC2>1"], fill=red_fill),
    )

    # --- Payment Cards: the card-upload columns, parents before their children ---
    cards_ws = wb.create_sheet("Payment Cards")
    card_headers = [
        "Card Label / Login ID", "Cardholder Name", "Bank", "Company", "Parent Card",
        "Card ID", "Type", "Last 5", "Same Last 5 Count", "Order Count", "Order IDs",
        "Correct Card Label / Login ID", "Correct Cardholder Name", "Correct Bank",
        "Correct Company", "Correct Parent Card",
    ]
    card_fills = [HEADER_FILL] * 5 + [ID_FILL] * 6 + [EDIT_FILL] * 5
    _header(cards_ws, card_headers, card_fills)
    _widths(cards_ws, [32, 22, 16, 40, 32, 12, 12, 12, 18, 14, 55, 32, 24, 16, 40, 32])
    _comment(cards_ws, 1, "This is the label stored today. Parents are listed before the child cards that point at them, which is the order a card upload expects.")
    _comment(cards_ws, 6, "Unique card id. Use this, not the label, when two cards look the same.")
    _comment(cards_ws, 11, "Order IDs that use this card. A long list says to filter the Orders sheet by this Card ID.")
    _comment(cards_ws, 12, "Fill this in only when this card's label is wrong. A blank cell means keep the label that is already stored.")

    for card in cards:
        ids = card["order_ids"]
        if not ids:
            id_text = None
        elif len(ids) <= 15:
            id_text = ", ".join(ids)
        else:
            id_text = f"{len(ids)} orders — filter the Orders sheet by Card ID {card['card_id']}"
        cards_ws.append((
            card["label"],
            card["holder"],
            card["bank"],
            card["company"],
            card["parent_label"],
            card["card_id"],
            card["type"],
            card["last5"],
            card["same_last5"] if card["last5"] else None,
            len(ids),
            id_text,
            None, None, None, None, None,
        ))
    last_card_row = cards_ws.max_row
    for row in cards_ws.iter_rows(min_row=2, max_row=last_card_row, min_col=8, max_col=8):
        row[0].number_format = "@"
    cards_ws.auto_filter.ref = f"A1:P{last_card_row}"
    cards_ws.conditional_formatting.add(
        f"A2:P{last_card_row}",
        FormulaRule(formula=["$I2>1"], fill=red_fill),
    )

    # --- Same last 5: only the cards that can be mixed up ---
    dup_ws = wb.create_sheet("Same Last 5")
    dup_headers = [
        "Last 5", "Cards with this last 5", "Card ID", "Type", "Card Label / Login ID",
        "Cardholder Name", "Bank", "Company", "Parent Card", "Parent Card ID",
        "Order Count", "Order IDs",
    ]
    _header(dup_ws, dup_headers, [HEADER_FILL] * len(dup_headers))
    _widths(dup_ws, [12, 22, 12, 12, 32, 22, 16, 40, 32, 16, 14, 55])
    _comment(dup_ws, 1, "Only last-5 values that belong to more than one card. Rows with the same last 5 are the ones that get mixed up.")

    duplicates = [c for c in cards if c["last5"] and c["same_last5"] > 1]
    duplicates.sort(key=lambda c: (c["last5"], 0 if c["type"] == "Parent" else 1, c["card_id"]))
    for card in duplicates:
        ids = card["order_ids"]
        if not ids:
            id_text = None
        elif len(ids) <= 15:
            id_text = ", ".join(ids)
        else:
            id_text = f"{len(ids)} orders — filter the Orders sheet by Card ID {card['card_id']}"
        dup_ws.append((
            card["last5"],
            card["same_last5"],
            card["card_id"],
            card["type"],
            card["label"],
            card["holder"],
            card["bank"],
            card["company"],
            card["parent_label"],
            card["parent_id"],
            len(ids),
            id_text,
        ))
    last_dup_row = dup_ws.max_row
    for row in dup_ws.iter_rows(min_row=2, max_row=max(last_dup_row, 2), min_col=1, max_col=1):
        row[0].number_format = "@"
    if last_dup_row >= 2:
        dup_ws.auto_filter.ref = f"A1:L{last_dup_row}"

    # --- Names, so a correction matches Master Data exactly ---
    names_ws = wb.create_sheet("Company and Bank names")
    _header(names_ws, ["Company", "Bank"], [HEADER_FILL, HEADER_FILL])
    _widths(names_ws, [46, 24])
    for i in range(max(len(companies), len(banks))):
        names_ws.append((
            companies[i] if i < len(companies) else None,
            banks[i] if i < len(banks) else None,
        ))
    names_ws.auto_filter.ref = f"A1:B{names_ws.max_row}"
    names_ws.oddHeader.left.text = ""

    def _list_validation(formula, title, message):
        return DataValidation(
            type="list",
            formula1=formula,
            allow_blank=True,
            showErrorMessage=True,
            errorTitle=title,
            error=message,
        )

    company_formula = f"='Company and Bank names'!$A$2:$A${max(len(companies), 2)}"
    bank_formula = f"='Company and Bank names'!$B$2:$B${max(len(banks), 2)}"
    order_company_dv = _list_validation(company_formula, "Unknown company", "Pick a company from the list. The name has to match Master Data exactly.")
    order_bank_dv = _list_validation(bank_formula, "Unknown bank", "Pick a bank from the list. The name has to match Master Data exactly.")
    card_company_dv = _list_validation(company_formula, "Unknown company", "Pick a company from the list. The name has to match Master Data exactly.")
    card_bank_dv = _list_validation(bank_formula, "Unknown bank", "Pick a bank from the list. The name has to match Master Data exactly.")
    order_company_dv.add(f"AD2:AD{last_order_row}")
    order_bank_dv.add(f"AE2:AE{last_order_row}")
    card_company_dv.add(f"O2:O{last_card_row}")
    card_bank_dv.add(f"N2:N{last_card_row}")
    ws.add_data_validation(order_company_dv)
    ws.add_data_validation(order_bank_dv)
    cards_ws.add_data_validation(card_company_dv)
    cards_ws.add_data_validation(card_bank_dv)

    # --- How to correct ---
    help_ws = wb.create_sheet("How to correct", 0)
    help_ws.sheet_view.showGridLines = False
    help_ws.page_setup.orientation = "landscape"
    help_ws.page_setup.fitToPage = True
    help_ws.page_setup.fitToWidth = 1
    help_ws.page_setup.fitToHeight = 1
    help_ws.page_setup.paperSize = help_ws.PAPERSIZE_TABLOID
    help_ws.sheet_properties.pageSetUpPr.fitToPage = True
    help_ws.oddFooter.right.text = "Page &P of &N"
    help_ws.oddFooter.left.text = "Source: order management database, 2 November 2026"

    help_ws["A1"] = "Parent cards, child cards, and the orders that use them"
    help_ws["A1"].font = SECTION_FONT
    help_ws.merge_cells("A1:F1")
    help_ws["A2"] = (
        "This is a copy of what is stored today, written in the same columns the Excel upload uses. "
        "Source: the order management database, exported 2 November 2026. "
        "The full card number is not in this file. A card is identified by Card ID plus the last 5 digits."
    )
    help_ws["A2"].font = BODY_FONT
    help_ws["A2"].alignment = WRAP
    help_ws.merge_cells("A2:F2")
    help_ws.row_dimensions[2].height = 48

    counts = [
        (5, "Order rows", "=COUNTA(Orders!A:A)-1", "One row per product line, in the order-upload columns."),
        (6, "Payment cards", "=COUNTA('Payment Cards'!A:A)-1", "Every parent and child card. Parents are listed before their children."),
        (7, "Parent cards", '=COUNTIF(\'Payment Cards\'!G:G,"Parent")', "A row with Parent Card left blank."),
        (8, "Child cards", '=COUNTIF(\'Payment Cards\'!G:G,"Child")', "A row whose Parent Card column names the parent."),
        (9, "Cards that share a last 5", "=COUNTA('Same Last 5'!A:A)-1", "These are on the Same Last 5 sheet. A red row on Orders or Payment Cards is one of them."),
        (10, "Orders on a shared last 5", '=COUNTIF(Orders!AC:AC,">1")', "Filter the Orders sheet where Same Last 5 Count is greater than 1."),
    ]
    help_ws["A4"] = "What is in the file"
    help_ws["A4"].font = LABEL_FONT
    for row, label, formula, note in counts:
        help_ws.cell(row, 1, label).font = LABEL_FONT
        cell = help_ws.cell(row, 2, formula)
        cell.font = Font(name="Arial", size=12, bold=True)
        cell.number_format = "#,##0"
        help_ws.cell(row, 3, note).font = BODY_FONT

    help_ws["A12"] = "How a card sits on an order"
    help_ws["A12"].font = LABEL_FONT
    help_ws["A13"] = (
        "Parent Card / Login ID is the parent (or the net-banking login, for an RTGS row). "
        "Child Card is filled only when that order used a child card. "
        "Company and Bank are the names stored on the order. "
        "Card Company and Card Bank are the names stored on the card itself. "
        "If those two pairs differ, the order and the card were not given the same company or bank."
    )
    help_ws["A13"].font = BODY_FONT
    help_ws["A13"].alignment = WRAP
    help_ws.merge_cells("A13:F13")
    help_ws.row_dimensions[13].height = 48

    help_ws["A15"] = "How to mark a correction"
    help_ws["A15"].font = LABEL_FONT
    help_ws["A16"] = (
        "Yellow columns are the only cells to type in. Fill one in only on a row that is wrong, and leave it blank when the stored value is already right. "
        "Do not change Order ID or Card ID. Those two values are how a correction is matched back to the right row, including when two cards show the same last 5. "
        "Company and Bank on a yellow column have a dropdown. The name has to be one of the names on the Company and Bank names sheet. "
        "Uploading this file through the normal order import will not replace an existing order. An Order ID that is already in the database is skipped. "
        "Send the corrected file back. The Order ID and the Card ID on the row are what get the wrong card replaced."
    )
    help_ws["A16"].font = BODY_FONT
    help_ws["A16"].alignment = WRAP
    help_ws.merge_cells("A16:F16")
    help_ws.row_dimensions[16].height = 72

    help_ws["A18"] = "Example of a correction (this row is not in the database)"
    help_ws["A18"].font = LABEL_FONT
    example_headers = ["Order ID", "Card ID", "Card Last 5", "Company", "Bank", "Parent Card / Login ID", "Child Card", "Correct Parent Card / Login ID", "Correct Child Card"]
    for col, title in enumerate(example_headers, start=1):
        cell = help_ws.cell(19, col, title)
        cell.font = EDIT_FONT if col >= 8 else HEADER_FONT
        cell.fill = EDIT_FILL if col >= 8 else HEADER_FILL
        cell.alignment = HEADER_ALIGN
    example = ["ORD-EXAMPLE", 37741, "07676", "Perfect Telelinks Private Limited", "HDFC", "Card •••• 96371", "Card •••• 07676", "HDFC Corp Card 1", "5498XXXXXXXX1234"]
    for col, value in enumerate(example, start=1):
        cell = help_ws.cell(20, col, value)
        cell.font = BLUE_FONT if col >= 8 else BODY_FONT
        if col >= 8:
            cell.fill = PatternFill("solid", fgColor="FFF2CC")
        if col == 3:
            cell.number_format = "@"
    help_ws["A21"] = (
        "In the example, Card ID 37741 and Order ID ORD-EXAMPLE stay as they are, so the correction cannot land on a different card that also ends in 07676. "
        "The yellow cells are the new parent and the new child. Blue text is an example you type. Black numbers elsewhere in this sheet are counts of the real rows."
    )
    help_ws["A21"].font = BODY_FONT
    help_ws["A21"].alignment = WRAP
    help_ws.merge_cells("A21:I21")
    help_ws.row_dimensions[21].height = 36

    help_ws["A23"] = "Parent cards with no last 5"
    help_ws["A23"].font = LABEL_FONT
    help_ws["A24"] = (
        "These cards have a label and no last 5, so they cannot be matched by digits. "
        "They are listed here as they are stored. Card 5.08637E+15 was saved from a number Excel had already turned into scientific notation."
        if no_last5 else "Every card has a last 5."
    )
    help_ws["A24"].font = BODY_FONT
    help_ws["A24"].alignment = WRAP
    help_ws.merge_cells("A24:F24")
    help_ws.row_dimensions[24].height = 32
    for col, title in enumerate(["Card ID", "Type", "Card Label / Login ID", "Bank", "Company", "Order Count"], start=1):
        cell = help_ws.cell(25, col, title)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
    for i, card in enumerate(no_last5):
        r = 26 + i
        values = [card["card_id"], card["type"], card["label"], card["bank"], card["company"], len(card["order_ids"])]
        for col, value in enumerate(values, start=1):
            cell = help_ws.cell(r, col, value)
            cell.font = BODY_FONT

    help_ws.column_dimensions["A"].width = 34
    help_ws.column_dimensions["B"].width = 42
    help_ws.column_dimensions["C"].width = 38
    help_ws.column_dimensions["D"].width = 22
    help_ws.column_dimensions["E"].width = 28
    help_ws.column_dimensions["F"].width = 36
    for col in range(7, 10):
        help_ws.column_dimensions[get_column_letter(col)].width = 36
    help_ws.row_dimensions[1].height = 22
    help_ws.freeze_panes = "A4"
    help_ws.sheet_view.zoomScale = 110
    help_ws.print_title_rows = "1:2"
    help_ws.page_setup.horizontalCentered = True

    help_ws.oddHeader.left.text = "How to correct a card"

    wb.properties.title = "Parent and child cards"
    wb.properties.creator = "Order management"
    wb.properties.subject = "Cards and orders in the upload column layout, exported 2 November 2026"
    wb.save(OUT)
    print(f"orders {len(order_rows)}")
    print(f"cards {len(cards)}")
    print(f"parents {sum(1 for c in cards if c['type']=='Parent')}")
    print(f"children {sum(1 for c in cards if c['type']=='Child')}")
    print(f"duplicate_cards {len(duplicates)}")
    print(f"no_last5 {len(no_last5)}")
    print(OUT)


if __name__ == "__main__":
    main()
