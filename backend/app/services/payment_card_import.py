"""Bulk import for Payment Cards - same validate/preview/confirm shape as the other bulk
imports, for setting up your real cards up front (e.g. "2 under ICICI, 14 under HDFC") instead
of letting them get created one label at a time, implicitly, the first time an order happens
to reference one.

Deliberately never accepts a real card number - same PCI boundary as everywhere else in this
app (see resolve_or_create_card's docstring): a bulk file creates label-only cards, with a
proper Bank/Company attached. If you ever want the actual encrypted number stored against one
of these, that's still only ever entered by hand through Master Data > Payment Cards > Edit,
never through a spreadsheet.
"""

import re
import time
import uuid
from dataclasses import dataclass, field
from io import BytesIO

import pandas as pd
from sqlalchemy.orm import Session

from app.models.funds import Bank, Company
from app.models.payment_card import PaymentCard
from app.services.lookup_resolver import _parent_fund_fields, _trailing_last5, _warn_new_parent, begin_new_parent_warnings, existing_parent_card

COLUMN_ALIASES = {
    "cardlabelloginid": "card_label",  # the template's actual header, normalized
    "cardlabel": "card_label",
    "card": "card_label",
    "label": "card_label",
    "loginid": "card_label",  # a Net Banking / RTGS login ID is stored the same way - just a label
    "cardholdername": "cardholder_name",
    "cardholder": "cardholder_name",
    "name": "cardholder_name",
    "bank": "bank_name",
    "bankname": "bank_name",
    "company": "company_name",
    "companyname": "company_name",
    "parentcard": "parent_card_label",
    "parentcardlabel": "parent_card_label",
}


def _normalize_header(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h).strip().lower())


def _clean_str(v) -> str | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip()
    return s or None


@dataclass
class PendingCardImport:
    rows: list[dict]
    created_at: float = field(default_factory=time.time)


_PENDING: dict[str, PendingCardImport] = {}
PENDING_TTL_SECONDS = 3600


def _prune_pending():
    cutoff = time.time() - PENDING_TTL_SECONDS
    for token in [t for t, p in _PENDING.items() if p.created_at < cutoff]:
        del _PENDING[token]


def preview_payment_card_import(db: Session, file_bytes: bytes) -> dict:
    _prune_pending()
    df = pd.read_excel(BytesIO(file_bytes), dtype=object)
    df.columns = [COLUMN_ALIASES.get(_normalize_header(c), _normalize_header(c)) for c in df.columns]
    rows = df.to_dict(orient="records")

    banks_by_name = {b.bank_name.lower(): b.bank_id for b in db.query(Bank).all()}
    companies_by_name = {c.company_name.lower(): c.company_id for c in db.query(Company).all()}
    existing_labels = {label.lower() for (label,) in db.query(PaymentCard.card_label).filter(PaymentCard.card_label.isnot(None))}
    # A parent referenced by label - either already in the database, or defined by an earlier
    # row in this same file (so "2 ICICI parents + their children" works in one upload,
    # provided the parent rows come first - same left-to-right assumption the row-by-row
    # order errors/duplicates lists already make).
    known_parent_labels = {label.lower() for label in existing_labels}

    seen_labels: set[str] = set()
    valid: list[dict] = []
    errors: list[dict] = []
    duplicates: list[dict] = []

    for i, row in enumerate(rows, start=2):
        card_label = _clean_str(row.get("card_label"))
        row_errors = []

        if not card_label:
            row_errors.append("Card Label / Login ID is missing")

        bank_name = _clean_str(row.get("bank_name"))
        bank_id = None
        if bank_name:
            bank_id = banks_by_name.get(bank_name.lower())
            if bank_id is None:
                row_errors.append(f"Unknown bank '{bank_name}' - add it under Master Data > Banks first")

        company_name = _clean_str(row.get("company_name"))
        company_id = None
        if company_name:
            company_id = companies_by_name.get(company_name.lower())
            if company_id is None:
                row_errors.append(f"Unknown company '{company_name}' - add it under Master Data > Companies first")

        parent_label = _clean_str(row.get("parent_card_label"))
        if parent_label:
            if parent_label.lower() not in known_parent_labels:
                row_errors.append(
                    f"Parent Card '{parent_label}' doesn't exist yet - either add it under Master Data > "
                    "Payment Cards first, or put its own row earlier in this file."
                )
        else:
            # A card with no parent is itself a parent - a Bank is expected so the Funds
            # ledger has somewhere real to attribute its spend to. (A child left blank
            # inherits its parent's bank automatically at confirm time - see
            # resolve_or_create_card - so this rule only applies to parents.)
            if not bank_name:
                row_errors.append("Bank is required for a parent card (a child inherits its parent's bank if left blank)")

        if card_label and card_label.lower() in (seen_labels | existing_labels):
            duplicates.append({"row_number": i, "errors": ["This card label already exists"], "data": row})
            continue
        if row_errors:
            errors.append({"row_number": i, "errors": row_errors, "data": row})
            continue

        if card_label:
            seen_labels.add(card_label.lower())
            known_parent_labels.add(card_label.lower())  # so a later row can be its child

        valid.append(
            {
                "card_label": card_label,
                "cardholder_name": _clean_str(row.get("cardholder_name")),
                "bank_id": bank_id,
                "company_id": company_id,
                "parent_card_label": parent_label,
            }
        )

    token = str(uuid.uuid4())
    _PENDING[token] = PendingCardImport(rows=valid)

    return {
        "import_token": token,
        "total_rows": len(rows),
        "valid_rows": len(valid),
        "error_rows": len(errors),
        "duplicate_rows": len(duplicates),
        "errors": errors,
        "duplicates": duplicates,
    }


def confirm_payment_card_import(db: Session, import_token: str) -> dict:
    pending = _PENDING.get(import_token)
    if pending is None:
        raise ValueError("This import has expired or was already confirmed - please re-upload and preview again")

    # Parents first (rows with no parent_card_label), so their card_id exists by the time a
    # child row in this same file looks it up by label.
    by_label: dict[str, int] = {
        label.lower(): card_id
        for card_id, label in db.query(PaymentCard.card_id, PaymentCard.card_label).filter(PaymentCard.card_label.isnot(None))
    }
    parents = [r for r in pending.rows if not r["parent_card_label"]]
    children = [r for r in pending.rows if r["parent_card_label"]]

    inserted = 0
    new_parent_warnings = begin_new_parent_warnings()
    for row in parents:
        last5 = _trailing_last5(row["card_label"] or "")
        existing = existing_parent_card(db, last5, row["bank_id"], row["company_id"])
        if existing is not None:
            by_label[row["card_label"].lower()] = existing.card_id
            continue
        card = PaymentCard(
            card_label=row["card_label"], cardholder_name=row["cardholder_name"],
            card_last5=last5,
            bank_id=row["bank_id"], company_id=row["company_id"],
        )
        db.add(card)
        db.flush()
        _warn_new_parent(card)
        by_label[row["card_label"].lower()] = card.card_id
        inserted += 1

    for row in children:
        parent_id = by_label.get(row["parent_card_label"].lower())
        inherited_bank_id, inherited_company_id = _parent_fund_fields(db, parent_id)
        last5 = _trailing_last5(row["card_label"] or "")
        company_id = row["company_id"] or inherited_company_id
        if last5 and company_id is not None:
            already = (
                db.query(PaymentCard)
                .filter(PaymentCard.company_id == company_id, PaymentCard.card_last5 == last5)
                .first()
            )
            if already is not None:
                continue
        card = PaymentCard(
            card_label=row["card_label"], cardholder_name=row["cardholder_name"],
            card_last5=last5,
            bank_id=row["bank_id"] or inherited_bank_id,
            company_id=company_id,
            parent_card_id=parent_id,
        )
        db.add(card)
        inserted += 1

    db.commit()
    del _PENDING[import_token]
    return {"inserted": inserted, "skipped": 0, "warnings": new_parent_warnings}
