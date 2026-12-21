"""Bulk Excel import for inward fund entries - same validate-then-confirm shape as
app/services/excel_import.py. Unlike the order import, Company/Bank/Payment Mode are all
strict lookups here too (never auto-created) - see resolve_bank_by_name/
resolve_company_by_name in lookup_resolver.py.
"""

import re
import time
import uuid
from dataclasses import dataclass, field
from io import BytesIO

import pandas as pd
from sqlalchemy.orm import Session

from app.models.funds import Bank, InwardFund
from app.services.import_helpers import clean_str as _clean_str, parse_date as _parse_date
from app.services.lookup_resolver import (
    find_card_by_label_or_digits,
    resolve_bank_by_name,
    resolve_company_by_name,
    resolve_payment_method,
)

PENDING_TTL_SECONDS = 3600

FUND_COLUMN_ALIASES = {
    "company": "company_name_raw",
    "companyname": "company_name_raw",
    "bank": "bank_name_raw",
    "bankname": "bank_name_raw",
    "parentcard": "card_label_raw",
    "card": "card_label_raw",
    "cardlabel": "card_label_raw",
    "loginid": "card_label_raw",
    "paymentmode": "payment_method",
    "paymentmethod": "payment_method",
    "amount": "amount_raw",
    "date": "fund_date",
    "funddate": "fund_date",
    "referenceno": "reference_no",
    "reference": "reference_no",
    "utrno": "reference_no",
    "remarks": "remarks",
    "notes": "remarks",
}


def _normalize_header(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h).strip().lower())


def _read_excel_rows(file_bytes: bytes) -> list[dict]:
    df = pd.read_excel(BytesIO(file_bytes), dtype=object)
    df.columns = [FUND_COLUMN_ALIASES.get(_normalize_header(c), _normalize_header(c)) for c in df.columns]
    return df.to_dict(orient="records")


@dataclass
class RowResult:
    row_number: int
    ok: bool
    errors: list[str] = field(default_factory=list)
    cleaned: dict | None = None
    raw: dict | None = None


def _validate_row(db: Session, row: dict, row_number: int) -> RowResult:
    errors: list[str] = []

    company_name = _clean_str(row.get("company_name_raw"))
    company_id = None
    if not company_name:
        errors.append("Company is missing")
    else:
        try:
            company_id = resolve_company_by_name(db, company_name)
        except ValueError as exc:
            errors.append(str(exc))

    bank_name = _clean_str(row.get("bank_name_raw"))
    bank_id = None
    if not bank_name:
        errors.append("Bank is missing")
    else:
        try:
            bank_id = resolve_bank_by_name(db, bank_name)
        except ValueError as exc:
            errors.append(str(exc))

    method_name = _clean_str(row.get("payment_method"))
    payment_method_id = None
    if not method_name:
        errors.append("Payment Mode is missing")
    else:
        try:
            payment_method_id = resolve_payment_method(db, method_name)
        except ValueError as exc:
            errors.append(str(exc))

    amount = None
    raw_amount = row.get("amount_raw")
    if raw_amount is None or (isinstance(raw_amount, float) and pd.isna(raw_amount)):
        errors.append("Amount is missing")
    else:
        try:
            amount = float(raw_amount)
            if amount <= 0:
                errors.append("Amount must be greater than 0")
        except (ValueError, TypeError):
            errors.append(f"Amount '{raw_amount}' is not a number")

    fund_date = _parse_date(row.get("fund_date"))
    if fund_date is None:
        errors.append(f"Date '{row.get('fund_date')}' could not be understood")

    # Which specific card/login this deposit topped up, if any - optional, strict lookup
    # (never auto-created here; add the card first under Master Data > Payment Cards, or
    # its own Bulk Import). Its own Bank/Company win over this row's when both are given -
    # same rule Orders already follows for a Card payment.
    card_label = _clean_str(row.get("card_label_raw"))
    card_id = None
    if card_label:
        card, ambiguous = find_card_by_label_or_digits(db, card_label, bank_id, company_id)
        if ambiguous:
            errors.append(f"'{card_label}' matches more than one card ending in those digits - use the last 5 digits instead of 4")
        elif card is None:
            errors.append(f"Unknown card/login '{card_label}' - add it under Master Data > Payment Cards first")
        else:
            card_id = card.card_id
            bank_id = card.bank_id or bank_id
            company_id = card.company_id or company_id

    # ICICI and INDUSIND pool every card's deposit into one shared balance - a deposit with
    # no card at all becomes a "No Card Recorded" bucket the per-card Fund Balance view
    # can't show money for correctly (see app/routes/funds.py::_require_card_for_pooled_bank,
    # which enforces the same rule for a manually-entered deposit).
    if not card_id and bank_id and not errors:
        bank = db.get(Bank, bank_id)
        if bank and bank.bank_name in {"ICICI", "INDUSIND"}:
            errors.append(f"A Parent Card is required for {bank.bank_name} deposits - add a Card/Login ID column value")

    reference_no = _clean_str(row.get("reference_no"))
    remarks = _clean_str(row.get("remarks"))

    if errors:
        return RowResult(row_number=row_number, ok=False, errors=errors, raw=row)

    cleaned = {
        "company_id": company_id,
        "bank_id": bank_id,
        "payment_method_id": payment_method_id,
        "card_id": card_id,
        "amount": amount,
        "fund_date": fund_date,
        "reference_no": reference_no,
        "remarks": remarks,
    }
    return RowResult(row_number=row_number, ok=True, cleaned=cleaned)


@dataclass
class PendingFundImport:
    rows: list[dict]
    created_at: float = field(default_factory=time.time)


_PENDING_FUND_IMPORTS: dict[str, PendingFundImport] = {}


def _prune_pending():
    cutoff = time.time() - PENDING_TTL_SECONDS
    expired = [t for t, p in _PENDING_FUND_IMPORTS.items() if p.created_at < cutoff]
    for t in expired:
        del _PENDING_FUND_IMPORTS[t]


def preview_fund_import(db: Session, file_bytes: bytes) -> dict:
    _prune_pending()
    rows = _read_excel_rows(file_bytes)
    results = [_validate_row(db, row, i) for i, row in enumerate(rows, start=2)]

    valid = [r for r in results if r.ok]
    errors = [r for r in results if not r.ok]

    token = str(uuid.uuid4())
    _PENDING_FUND_IMPORTS[token] = PendingFundImport(rows=[r.cleaned for r in valid])

    return {
        "import_token": token,
        "total_rows": len(rows),
        "valid_rows": len(valid),
        "error_rows": len(errors),
        "errors": [{"row_number": r.row_number, "errors": r.errors, "data": r.raw or {}} for r in errors],
    }


def confirm_fund_import(db: Session, import_token: str, created_by: int) -> dict:
    pending = _PENDING_FUND_IMPORTS.get(import_token)
    if pending is None:
        raise ValueError("This import has expired or was already confirmed - please re-upload and preview again")

    inserted = 0
    for row in pending.rows:
        db.add(InwardFund(**row, created_by=created_by))
        inserted += 1
    db.commit()
    del _PENDING_FUND_IMPORTS[import_token]
    return {"inserted": inserted}
