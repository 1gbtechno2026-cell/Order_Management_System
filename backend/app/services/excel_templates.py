"""Sample files for the Import Excel screen, so the Ordering team knows exactly which
columns to fill in before uploading their real data. Kept in sync with the column
aliases in excel_import.py / excel_status_import.py by hand - if those alias lists
change, update the header list and instructions here too.
"""

from io import BytesIO

import pandas as pd
from sqlalchemy.orm import Session

from app.models.funds import Bank, Company
from app.models.lookups import CustomerType, PaymentMethod
from app.models.platform import OrderingPlatform


def _write_workbook(sheets: dict[str, pd.DataFrame]) -> bytes:
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, index=False, sheet_name=name)
            sheet = writer.sheets[name]
            for i, col in enumerate(df.columns, start=1):
                width = max(14, min(50, int(df[col].astype(str).str.len().max() or 14) + 2))
                sheet.column_dimensions[sheet.cell(row=1, column=i).column_letter].width = width
    buffer.seek(0)
    return buffer.read()


def _active_names(db: Session, model, name_attr: str) -> list[str]:
    col = getattr(model, name_attr)
    status_col = getattr(model, "status", None)
    q = db.query(col)
    if status_col is not None:
        q = q.filter(status_col.is_(True))
    return [v for (v,) in q.order_by(col).all()]


def _add_dropdown(sheet, column_letter: str, choices: list[str], *, max_rows: int = 500) -> None:
    """A hidden 'Lists' sheet in the same workbook holds the real choices (an Excel dropdown
    can't read a Python list directly); the visible column just validates against that range.
    This is what turns "CNCLD" / "calcelled" / "cancel" into one pick-one dropdown instead of
    three ways to misspell the same status - and makes every other free-text column here
    (Payment Method, Platform, ...) a deliberate choice rather than a guess at entry time."""
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    if not choices:
        return
    wb = sheet.parent
    if "Lists" not in wb.sheetnames:
        lists_sheet = wb.create_sheet("Lists")
        lists_sheet.sheet_state = "hidden"
        next_col = 1
    else:
        lists_sheet = wb["Lists"]
        next_col = lists_sheet.max_column + 1 if lists_sheet.cell(1, 1).value else 1
    list_col_letter = get_column_letter(next_col)
    for i, choice in enumerate(choices, start=1):
        lists_sheet.cell(row=i, column=next_col, value=choice)
    dv = DataValidation(
        type="list",
        formula1=f"Lists!${list_col_letter}$1:${list_col_letter}${len(choices)}",
        allow_blank=True,
        showErrorMessage=True,
        errorTitle="Not in the list",
        error="Pick one of the values from the dropdown - free text here is exactly what causes mismatched spellings later.",
    )
    dv.add(f"{column_letter}2:{column_letter}{max_rows}")
    sheet.add_data_validation(dv)


def build_order_import_template(db: Session) -> bytes:
    # This is the exact, standing column layout handed to the Ordering team - Model Code
    # identifies the exact product (Master Data > Variants > Code). GST identity is typed
    # directly per row (GST Name / GST No / Pin Code) rather than through a Billing Party
    # short code - a single GST No. can genuinely ship to many different pincodes order to
    # order, and a one-code-per-pincode scheme doesn't hold up against that; typing the
    # three plainly means every row is correct on its own regardless of what pincode this
    # exact GST party used last time. The same GST No. across many rows still resolves to
    # one Billing Party underneath (see resolve_or_create_billing_party) - only the row's
    # own Pincode varies, never the party record itself.
    #
    # Company is its own column (filled in by the Ordering team per row) rather than left to
    # the Default Company picked on the import screen - a value here always overrides that
    # default, so a row is correct on its own no matter what's selected at upload time.
    #
    # Platform / Payment Method / Ordering Method / Company / Bank are dropdown-validated
    # against whatever's actually configured under Master Data right now (see _add_dropdown
    # below) - Payment Method is always an explicit pick here, never inferred from which
    # other columns happen to be filled in.
    sample = pd.DataFrame(
        [
            {
                "Order ID": "ORD-10234",
                "Order Date": "2026-09-03",
                "Platform": "Flipkart",
                "Model Code": "7K2Q9M",
                "Quantity": 2,
                "Amount": 96000,
                "GST Name": "",
                "GST No": "",
                "Pin Code": "",
                "Payment Method": "COD",
                "Delivered Qty": 0,
                "Cancel Qty": 0,
                "Intransit Qty": 2,
                "Order By": "Admin",
                "Ordering Method": "B2C",
                "Platform ID": "amz-seller-01",
                "Platform Numbers": "9812345678",
                "Company": "",
                "Bank": "",
                "Parent Card / Login ID": "",
                "Child Card": "",
                "Shipment IDs": "",
                "Invoice Nos": "",
            },
            {
                "Order ID": "ORD-10235",
                "Order Date": "2026-09-04",
                "Platform": "Amazon",
                "Model Code": "9VNAPH",
                "Quantity": 1,
                "Amount": 47500,
                "GST Name": "DASHMOBILES PRIVATE LIMITED",
                "GST No": "06AALCD3578N1Z0",
                "Pin Code": "122016",
                "Payment Method": "Card",
                "Delivered Qty": 1,
                "Cancel Qty": 0,
                "Intransit Qty": 0,
                "Order By": "Admin",
                "Ordering Method": "B2C",
                "Platform ID": "",
                "Platform Numbers": "",
                "Company": "DASHMOBILES PRIVATE LIMITED",
                "Bank": "HDFC",
                "Parent Card / Login ID": "HDFC Company Card",
                "Child Card": "",
                "Shipment IDs": "FMPP4252216759 FMPP4252230188",
                "Invoice Nos": "LIAEGNS270002771 LIAEPCH270002774",
            },
            {
                "Order ID": "ORD-10236",
                "Order Date": "2026-09-04",
                "Platform": "Flipkart",
                "Model Code": "7K2Q9M",
                "Quantity": 1,
                "Amount": 48000,
                # Same GST No. as the row above, deliberately - one Billing Party record,
                # but this order ships to a different pincode, which is exactly the case
                # a Billing Party Code couldn't represent without a second, near-duplicate
                # party record.
                "GST Name": "DASHMOBILES PRIVATE LIMITED",
                "GST No": "06AALCD3578N1Z0",
                "Pin Code": "400059",
                "Payment Method": "RTGS",
                "Delivered Qty": 0,
                "Cancel Qty": 1,
                "Intransit Qty": 0,
                "Order By": "Admin",
                "Ordering Method": "B2C",
                "Platform ID": "",
                "Platform Numbers": "",
                "Company": "DASHMOBILES PRIVATE LIMITED",
                "Bank": "ICICI",
                "Parent Card / Login ID": "rtgs.dashmobile01",
                "Child Card": "",
                "Shipment IDs": "",
                "Invoice Nos": "",
            },
        ]
    )

    instructions = pd.DataFrame(
        [
            {"Column": "Order ID", "Required?": "Required", "Notes": "Must be unique across every platform. Duplicate Order IDs are skipped, not overwritten."},
            {"Column": "Order Date", "Required?": "Required", "Notes": "Any common date format is accepted, e.g. 2026-09-03 or 03/09/2026."},
            {"Column": "Platform", "Required?": "Required*", "Notes": "Pick from the dropdown - built from Master Data > Platforms right now. *Only needed per-row if you didn't pick a Default Platform on the import screen; a value here always overrides that default."},
            {"Column": "Model Code", "Required?": "Required", "Notes": "The product variant's short code (Master Data > Variants > Code column) - identifies the exact Brand/Model/Variant/Color in one value."},
            {"Column": "Quantity", "Required?": "Required", "Notes": "Whole number, greater than 0."},
            {"Column": "Amount", "Required?": "Required", "Notes": "The TOTAL for this order line (not per-unit) - Unit Price is calculated automatically as Amount ÷ Quantity."},
            {"Column": "GST Name", "Required?": "Optional", "Notes": "The buyer's registered GST name. Leave all three GST columns blank for a pure B2C order with no GST party. The same GST No. across many rows always resolves to the same Billing Party, whatever this row's own Pin Code says."},
            {"Column": "GST No", "Required?": "Optional", "Notes": "The buyer's GSTIN. A new Billing Party is created automatically the first time a GST No. is seen; every later row with that same GST No. reuses it."},
            {"Column": "Pin Code", "Required?": "Optional", "Notes": "This order's own delivery pincode - independent of any other order's, even for the exact same GST No./Name. This is the field that actually varies order to order, which a single Billing Party Code couldn't represent."},
            {"Column": "Payment Method", "Required?": "Optional", "Notes": "Pick from the dropdown - always type this explicitly, it is never guessed from which other columns happen to be filled in. Determines whether Bank/Parent Card are required - see below."},
            {"Column": "Delivered Qty / Cancel Qty / Intransit Qty", "Required?": "Required", "Notes": "The exact split of this line's Quantity: how many units are Delivered, Cancelled, and still Intransit. Blank counts as 0. The three numbers together must add up exactly to Quantity, even for a brand-new order not yet shipped (put the whole Quantity under Intransit Qty rather than leaving all three blank)."},
            {"Column": "Order By", "Required?": "Optional*", "Notes": "Employee name, must match an existing user under Users. *Required unless you set a default employee on the import screen."},
            {"Column": "Ordering Method", "Required?": "Optional", "Notes": "Pick from the dropdown (B2B or B2C). \"Customer Type\" is also accepted as a column name if that's what your file already calls it - both work identically."},
            {"Column": "Platform ID", "Required?": "Optional", "Notes": "The specific account/login this order was placed from (see Master Data > Platform Accounts) - not the same as the Platform column. A new one is created automatically if it doesn't exist yet."},
            {"Column": "Platform Numbers", "Required?": "Optional", "Notes": "The phone number tied to that Platform ID, if it has one - leave blank if not. Only used the first time that Platform ID is created; an existing account's stored number always wins."},
            {"Column": "Company", "Required?": "Required unless Payment Method is COD", "Notes": "Pick from the dropdown - which of your own business entities paid (Master Data > Companies). Fill this in on every non-COD row yourselves rather than relying on the Default Company picked on the import screen - a value here always overrides that default, and makes each row correct on its own regardless of what's selected at upload time."},
            {"Column": "Bank", "Required?": "Required unless Payment Method is COD", "Notes": "Pick from the dropdown - which bank the payment drew from (Master Data > Banks). Feeds the Funds balance dashboard. For a Card payment, only used the first time that card is created (a Child Card with no Bank of its own inherits its Parent's); an existing card's stored Bank always wins."},
            {"Column": "Parent Card / Login ID", "Required?": "Required for Card and RTGS payments", "Notes": "For Card: a card label/reference (never the actual card number). For RTGS (ONI): the net banking Login ID instead - ONI orders never involve a card at all, so this column just holds whichever one applies to the row's Payment Method. Not needed for COD. Created automatically if this value doesn't exist yet under Master Data > Payment Cards. If Child Card is also filled, Child Card is the one actually used on the order."},
            {"Column": "Child Card", "Required?": "Optional", "Notes": "A card label/reference for the specific (often one-off/virtual) card actually used - created automatically if new, and linked to Parent Card / Login ID when both are filled. Not applicable to RTGS/Login ID rows."},
            {"Column": "Shipment IDs", "Required?": "Optional", "Notes": "Courier tracking number(s) for this order line, space-separated if there's more than one (e.g. a 40-unit order often has 40). Not validated - stored as-is so a later Flyer/Tracking upload can match a delivery update back to this order."},
            {"Column": "Invoice Nos", "Required?": "Optional", "Notes": "Invoice number(s) for this order line, same idea as Shipment IDs - either one is enough for the Flyer/Tracking upload to find a match."},
            {"Column": "", "Required?": "", "Notes": ""},
            {"Column": "Note:", "Required?": "", "Notes": "This sheet doesn't need Model/Variant/Color columns - Model Code already carries that information. Those columns are still accepted if you'd rather use them instead of Model Code."},
            {"Column": "Note:", "Required?": "", "Notes": "A Billing Party \"GST Code\" column is still accepted too, for an old file that already has one - but GST Name/GST No/Pin Code is the recommended way now, since it handles the same GST No. being used with a different Pin Code order to order, which a single Code can't."},
            {"Column": "Note:", "Required?": "", "Notes": "Platform / Payment Method / Ordering Method / Company / Bank are all dropdowns, built live from Master Data - if a value you need isn't listed, add it there first (e.g. Master Data > Companies), then re-download this template."},
        ]
    )

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        sample.to_excel(writer, index=False, sheet_name="Orders")
        instructions.to_excel(writer, index=False, sheet_name="Instructions")
        for name, df in (("Orders", sample), ("Instructions", instructions)):
            sheet = writer.sheets[name]
            for i, col in enumerate(df.columns, start=1):
                width = max(14, min(50, int(df[col].astype(str).str.len().max() or 14) + 2))
                sheet.column_dimensions[sheet.cell(row=1, column=i).column_letter].width = width

        orders_sheet = writer.sheets["Orders"]
        col_letter = {name: chr(ord("A") + i) for i, name in enumerate(sample.columns)}
        _add_dropdown(orders_sheet, col_letter["Platform"], _active_names(db, OrderingPlatform, "platform_name"))
        _add_dropdown(orders_sheet, col_letter["Payment Method"], _active_names(db, PaymentMethod, "method_name"))
        _add_dropdown(orders_sheet, col_letter["Ordering Method"], _active_names(db, CustomerType, "customer_type"))
        _add_dropdown(orders_sheet, col_letter["Company"], _active_names(db, Company, "company_name"))
        _add_dropdown(orders_sheet, col_letter["Bank"], _active_names(db, Bank, "bank_name"))
    buffer.seek(0)
    return buffer.read()


def build_status_import_template() -> bytes:
    sample = pd.DataFrame(
        [
            {"Order ID": "ORD-10234", "Delivered Qty": 5, "Cancel Qty": 0, "Intransit Qty": 0},
            {"Order ID": "ORD-10235", "Delivered Qty": 0, "Cancel Qty": 5, "Intransit Qty": 0},
            {"Order ID": "ORD-10236", "Delivered Qty": 3, "Cancel Qty": 1, "Intransit Qty": 1},
        ]
    )
    instructions = pd.DataFrame(
        [
            {"Column": "Order ID", "Notes": "Must match an existing order's Order ID exactly."},
            {"Column": "Delivered Qty / Cancel Qty / Intransit Qty", "Notes": "The exact split of this order's quantity: how many units are Delivered, how many Cancelled, and how many still Intransit. Blank counts as 0. The three numbers together must add up exactly to the order's total quantity, even for a simple full-order update (e.g. fully Delivered = put the whole quantity under Delivered Qty, 0 under the other two). Re-uploading an order replaces its previous split entirely, it doesn't add to it."},
        ]
    )
    return _write_workbook({"Status Updates": sample, "Instructions": instructions})


def build_flyer_import_template() -> bytes:
    # Shaped after the real Flipkart/E-Kart flyer export (Tracking ID, Invoice No, Current
    # Status, Product Quantity - the other ~25 courier columns like Weight/Facility/Vertical
    # are ignored, not required). Any courier's export works as long as it has these.
    sample = pd.DataFrame(
        [
            {
                "Tracking ID": "FMPP4236388602",
                "Invoice No": "LIADCWZ270000799",
                "Current Status": "delivered",
                "Current Status Time": "2026-08-24 20:58",
                "Product Quantity": 1,
            },
            {
                "Tracking ID": "FMPP4236447720",
                "Invoice No": "LIAAVHU270000826",
                "Current Status": "Delivery_Update",
                "Current Status Time": "2026-08-24 22:15",
                "Product Quantity": 1,
            },
        ]
    )
    instructions = pd.DataFrame(
        [
            {"Column": "Tracking ID", "Required?": "One of Tracking ID / Invoice No", "Notes": "The courier's tracking number for this shipment. Matched against the Shipment IDs your order was imported with - see the main Orders template."},
            {"Column": "Invoice No", "Required?": "One of Tracking ID / Invoice No", "Notes": "Matched against the Invoice Nos your order was imported with, same idea as Tracking ID - either one finding a match is enough."},
            {"Column": "Current Status", "Required?": "Required", "Notes": "Only a row whose status means \"delivered\" changes anything. Every other status (Delivery_Update, RTO, In Transit, ...) is read, reported in the preview, and left untouched - it's not this file's job to say Cancelled/Returned/ONP, that still comes from the Status Update upload."},
            {"Column": "Current Status Time", "Required?": "Optional", "Notes": "Not currently stored - kept for your own reference in the sheet."},
            {"Column": "Product Quantity", "Required?": "Optional", "Notes": "Not currently checked against the order's own quantity - kept for your own reference in the sheet."},
            {"Column": "", "Required?": "", "Notes": ""},
            {"Column": "Note:", "Required?": "", "Notes": "An order only becomes matchable by this upload once it's been imported with a Shipment ID or Invoice No (see the main Orders template) - an order imported without either can't be found by a flyer yet."},
            {"Column": "Note:", "Required?": "", "Notes": "Every other column your courier's export includes (Weight, Facility, Vertical, Vendor, ...) is ignored - only the five above are read."},
        ]
    )
    return _write_workbook({"Flyer": sample, "Instructions": instructions})


def build_fund_import_template(db: Session) -> bytes:
    sample = pd.DataFrame(
        [
            {
                "Company": "DASHMOBILES PRIVATE LIMITED",
                "Bank": "ICICI",
                "Parent Card": "",
                "Payment Mode": "RTGS",
                "Amount": 10000000,
                "Date": "2026-09-01",
                "Reference No": "RTGS/2026090112345",
                "Remarks": "",
            },
            {
                "Company": "DASHMOBILES PRIVATE LIMITED",
                "Bank": "HDFC",
                "Parent Card": "HDFC Corp Card 1",
                "Payment Mode": "Card",
                "Amount": 500000,
                "Date": "2026-09-02",
                "Reference No": "",
                "Remarks": "Top-up for this specific card",
            },
        ]
    )
    instructions = pd.DataFrame(
        [
            {"Column": "Company", "Required?": "Required", "Notes": "Pick from the dropdown (Master Data > Companies). Overridden automatically by the Parent Card's own Company when one is given."},
            {"Column": "Bank", "Required?": "Required", "Notes": "Pick from the dropdown (Master Data > Banks). Overridden automatically by the Parent Card's own Bank when one is given."},
            {"Column": "Parent Card", "Required?": "Optional", "Notes": "Which specific card or login this deposit topped up, e.g. \"this RTGS deposit was for ICICI Parent Card XYZ\" - must already exist under Master Data > Payment Cards (add it there, or via that page's own Bulk Import, first). Leave blank for a plain bank-level deposit with no one card in mind."},
            {"Column": "Payment Mode", "Required?": "Required", "Notes": "Pick from the dropdown - however the funds actually arrived at the bank."},
            {"Column": "Amount", "Required?": "Required", "Notes": "The deposit amount, greater than 0."},
            {"Column": "Date", "Required?": "Required", "Notes": "Any common date format, e.g. 2026-09-01 or 01/09/2026."},
            {"Column": "Reference No", "Required?": "Optional", "Notes": "UTR/RTGS reference number, for matching against a bank statement later."},
            {"Column": "Remarks", "Required?": "Optional", "Notes": "Any free-text note."},
            {"Column": "", "Required?": "", "Notes": ""},
            {"Column": "Note:", "Required?": "", "Notes": "Each row adds to that Company + Bank + Payment Mode's balance on the Funds dashboard. It never subtracts - spend is calculated automatically from your ordering data."},
        ]
    )

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        sample.to_excel(writer, index=False, sheet_name="Inward Funds")
        instructions.to_excel(writer, index=False, sheet_name="Instructions")
        for name, df in (("Inward Funds", sample), ("Instructions", instructions)):
            sheet = writer.sheets[name]
            for i, col in enumerate(df.columns, start=1):
                width = max(14, min(50, int(df[col].astype(str).str.len().max() or 14) + 2))
                sheet.column_dimensions[sheet.cell(row=1, column=i).column_letter].width = width

        funds_sheet = writer.sheets["Inward Funds"]
        col_letter = {name: chr(ord("A") + i) for i, name in enumerate(sample.columns)}
        _add_dropdown(funds_sheet, col_letter["Company"], _active_names(db, Company, "company_name"))
        _add_dropdown(funds_sheet, col_letter["Bank"], _active_names(db, Bank, "bank_name"))
        _add_dropdown(funds_sheet, col_letter["Payment Mode"], _active_names(db, PaymentMethod, "method_name"))
    buffer.seek(0)
    return buffer.read()


def build_platform_account_import_template() -> bytes:
    sample = pd.DataFrame(
        [
            {
                "Platform": "Flipkart",
                "Account ID / Login": "flipkart-seller-042",
                "Phone No.": "9812345678",
                "Parent Email ID": "seller042@example.com",
                "Label": "Warehouse A",
            },
            {
                "Platform": "Amazon",
                "Account ID / Login": "amz-seller-017",
                "Phone No.": "",
                "Parent Email ID": "",
                "Label": "",
            },
        ]
    )
    instructions = pd.DataFrame(
        [
            {"Column": "Platform", "Required?": "Required", "Notes": "Must match an existing entry under Master Data > Platforms exactly (Flipkart, Amazon, OPPO, ...)."},
            {"Column": "Account ID / Login", "Required?": "Required", "Notes": "The login/account identifier for this platform. Each Platform + Account ID pair must be unique - duplicates are skipped, not overwritten."},
            {"Column": "Phone No.", "Required?": "Optional", "Notes": "The phone number linked to this account's login email."},
            {"Column": "Parent Email ID", "Required?": "Optional", "Notes": "The email this account was registered under."},
            {"Column": "Label", "Required?": "Optional", "Notes": "A friendly name, e.g. \"Warehouse A\" - shown in dropdowns instead of the raw Account ID when set."},
        ]
    )
    return _write_workbook({"Platform Accounts": sample, "Instructions": instructions})


def build_payment_card_import_template(db: Session) -> bytes:
    # For setting up real cards/logins up front (e.g. "2 under ICICI, 14 under HDFC") rather
    # than letting them get created implicitly, label-only, the first time an order happens to
    # reference one. Never a real card number here - same boundary as the Orders template's
    # Parent Card / Login ID column; if a card's actual number needs storing, that's still
    # only ever done by hand under Master Data > Payment Cards > Edit.
    sample = pd.DataFrame(
        [
            {
                "Card Label / Login ID": "HDFC Corp Card 1",
                "Cardholder Name": "",
                "Bank": "HDFC",
                "Company": "DASHMOBILES PRIVATE LIMITED",
                "Parent Card": "",
            },
            {
                "Card Label / Login ID": "HDFC Corp Card 2",
                "Cardholder Name": "",
                "Bank": "HDFC",
                "Company": "DASHMOBILES PRIVATE LIMITED",
                "Parent Card": "",
            },
            {
                "Card Label / Login ID": "rtgs.dashmobile01",
                "Cardholder Name": "",
                "Bank": "ICICI",
                "Company": "DASHMOBILES PRIVATE LIMITED",
                "Parent Card": "",
            },
            {
                "Card Label / Login ID": "5498XXXXXXXX1234",
                "Cardholder Name": "Rohit Sharma",
                "Bank": "",
                "Company": "",
                "Parent Card": "HDFC Corp Card 1",
            },
        ]
    )
    instructions = pd.DataFrame(
        [
            {"Column": "Card Label / Login ID", "Required?": "Required", "Notes": "A name your team already uses for this card, or - for RTGS/ONI - the net banking Login ID. Must be unique. Never the actual card number - see the Note below."},
            {"Column": "Cardholder Name", "Required?": "Optional", "Notes": "Whoever's name is on the card, if that matters to you."},
            {"Column": "Bank", "Required?": "Required for a parent (blank Parent Card)", "Notes": "Pick from the dropdown (Master Data > Banks). A child card (Parent Card filled in) inherits its parent's bank automatically if left blank here."},
            {"Column": "Company", "Required?": "Optional", "Notes": "Pick from the dropdown (Master Data > Companies) - which of your own business entities this card belongs to. A child card inherits its parent's company automatically if left blank here."},
            {"Column": "Parent Card", "Required?": "Optional", "Notes": "Leave blank if this row IS a parent card (the normal case - your 2 ICICI / 14 HDFC cards are all parents). Fill in with another row's exact Card Label only if this one is a supplementary/virtual card issued under it - that row must come earlier in the file, or already exist under Master Data > Payment Cards."},
            {"Column": "", "Required?": "", "Notes": ""},
            {"Column": "Note:", "Required?": "", "Notes": "This file never carries a real card number, by design - it only ever creates a label. If you need the actual encrypted number stored against one of these cards, add it afterwards by hand: Master Data > Payment Cards > Edit that row."},
        ]
    )

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        sample.to_excel(writer, index=False, sheet_name="Payment Cards")
        instructions.to_excel(writer, index=False, sheet_name="Instructions")
        for name, df in (("Payment Cards", sample), ("Instructions", instructions)):
            sheet = writer.sheets[name]
            for i, col in enumerate(df.columns, start=1):
                width = max(14, min(50, int(df[col].astype(str).str.len().max() or 14) + 2))
                sheet.column_dimensions[sheet.cell(row=1, column=i).column_letter].width = width

        cards_sheet = writer.sheets["Payment Cards"]
        col_letter = {name: chr(ord("A") + i) for i, name in enumerate(sample.columns)}
        _add_dropdown(cards_sheet, col_letter["Bank"], _active_names(db, Bank, "bank_name"))
        _add_dropdown(cards_sheet, col_letter["Company"], _active_names(db, Company, "company_name"))
    buffer.seek(0)
    return buffer.read()
