from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.auth.deps import get_current_user
from app.auth.roles import can_manage_payment_cards, can_read
from app.database import get_db
from app.models.funds import Bank
from app.models.payment_card import CardAccessLog, PaymentCard
from app.models.user import User
from app.schemas.common import Page
from app.schemas.payment_card import PaymentCardCreate, PaymentCardRead, PaymentCardReveal, PaymentCardUpdate
from app.services.encryption import clean_card_number, decrypt_card_number, encrypt_card_number, fingerprint_card_number
from app.services.lookup_resolver import _trailing_last5, _warn_new_parent, begin_new_parent_warnings, existing_parent_card
from app.utils.crud_router import _referencing_columns

router = APIRouter(prefix="/api/payment-cards", tags=["payment-cards"])

_CARD_REFERENCES = _referencing_columns(PaymentCard, "card_id")


@router.get("", response_model=Page[PaymentCardRead])
def list_cards(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    search: str | None = None,
    parents_only: bool = False,
    bank_id: int | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_read),
):
    query = db.query(PaymentCard).options(
        selectinload(PaymentCard.parent_card), selectinload(PaymentCard.bank), selectinload(PaymentCard.company)
    )
    if search:
        # A search still finds a specific child card by label even with parents_only on -
        # only the *default*, unfiltered view hides children, never a targeted lookup.
        query = query.filter(PaymentCard.card_label.ilike(f"%{search}%"))
    elif parents_only:
        query = query.filter(PaymentCard.parent_card_id.is_(None))
    if bank_id is not None:
        query = query.filter(PaymentCard.bank_id == bank_id)
    total = query.count()
    items = (
        query.outerjoin(Bank, PaymentCard.bank_id == Bank.bank_id)
        # Bank-wise, nulls (no bank recorded) last rather than first.
        .order_by(Bank.bank_name.is_(None), Bank.bank_name, PaymentCard.card_label)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    pages = max(1, (total + page_size - 1) // page_size)
    return Page(items=items, total=total, page=page, page_size=page_size, pages=pages)


@router.post("", response_model=PaymentCardRead, status_code=201)
def create_card(payload: PaymentCardCreate, db: Session = Depends(get_db), _user=Depends(can_manage_payment_cards)):
    card = PaymentCard(
        card_label=payload.card_label,
        cardholder_name=payload.cardholder_name,
        bank_id=payload.bank_id,
        company_id=payload.company_id,
        parent_card_id=payload.parent_card_id,
        is_floater=payload.is_floater,
        status=payload.status,
    )
    number = clean_card_number(payload.card_number) if payload.card_number else None
    last5 = number[-5:] if number else _trailing_last5(payload.card_label or "")
    if last5 and not number:
        card.card_last5 = last5
    if payload.parent_card_id is None and last5:
        existing = existing_parent_card(db, last5, payload.bank_id, payload.company_id)
        if existing is not None:
            if number and not existing.card_fingerprint:
                fingerprint = fingerprint_card_number(number)
                taken = db.query(PaymentCard.card_id).filter(PaymentCard.card_fingerprint == fingerprint).first()
                if taken is None:
                    existing.card_number_enc = encrypt_card_number(number)
                    existing.card_fingerprint = fingerprint
                    existing.card_last5 = last5
            db.commit()
            db.refresh(existing)
            return existing
    if number:
        card.card_number_enc = encrypt_card_number(number)
        card.card_last5 = last5
        card.card_fingerprint = fingerprint_card_number(number)
    warnings = begin_new_parent_warnings()
    db.add(card)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Could not save this card") from exc
    db.refresh(card)
    _warn_new_parent(card)
    card.new_parent_warning = warnings[0] if warnings else None
    return card


@router.get("/{card_id}", response_model=PaymentCardRead)
def get_card(card_id: int, db: Session = Depends(get_db), _user=Depends(can_read)):
    """Single-card lookup - needed by SearchableSelect to show a card's label when it's the
    current value of a field but not in that field's live search results (e.g. editing an
    order whose saved card doesn't match whatever's currently typed in the search box)."""
    card = db.get(
        PaymentCard,
        card_id,
        options=[selectinload(PaymentCard.parent_card), selectinload(PaymentCard.bank), selectinload(PaymentCard.company)],
    )
    if card is None:
        raise HTTPException(status_code=404, detail="Card not found")
    return card


@router.put("/{card_id}", response_model=PaymentCardRead)
def update_card(
    card_id: int, payload: PaymentCardUpdate, db: Session = Depends(get_db), _user=Depends(can_manage_payment_cards)
):
    card = db.get(PaymentCard, card_id)
    if card is None:
        raise HTTPException(status_code=404, detail="Not found")
    data = payload.model_dump(exclude_unset=True)
    card_number = data.pop("card_number", None)
    for key, value in data.items():
        setattr(card, key, value)
    if card_number:
        number = clean_card_number(card_number)
        card.card_number_enc = encrypt_card_number(number)
        card.card_last5 = number[-5:]
        card.card_fingerprint = fingerprint_card_number(number)
    db.commit()
    db.refresh(card)
    return card


@router.delete("/{card_id}")
def delete_or_disable_card(card_id: int, db: Session = Depends(get_db), _user=Depends(can_manage_payment_cards)):
    """Same smart-delete rule as every other master-data screen (see crud_router.py, which
    this reuses via _referencing_columns rather than duplicating): actually removed when
    nothing else references it - a child card, an order, a fund deposit, or even its own
    access-log history from being revealed - and disabled-in-place with a clear reason
    otherwise. Admin-only either way."""
    card = db.get(PaymentCard, card_id)
    if card is None:
        raise HTTPException(status_code=404, detail="Not found")

    blockers = []
    for table, fk_col in _CARD_REFERENCES:
        count = db.execute(select(func.count()).select_from(table).where(table.c[fk_col] == card_id)).scalar()
        if count:
            label = table.name.replace("_", " ")
            blockers.append(f"{count} {label}{'s' if count != 1 else ''}")

    if blockers:
        card.status = False
        db.commit()
        reason = f"Still used by {', '.join(blockers)}, so it can't be deleted without losing that history - disabled instead."
        return {"deleted": False, "disabled": True, "message": reason}

    db.delete(card)
    db.commit()
    return {"deleted": True, "disabled": False, "message": "Deleted."}


@router.post("/{card_id}/reveal", response_model=PaymentCardReveal)
def reveal_card_number(
    card_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _admin=Depends(can_manage_payment_cards),
):
    """Decrypts the full card number. Admin-only, and every call is logged (see section 6
    of the schema manifest - this is the audited counterpart to storing the full PAN)."""
    card = db.get(PaymentCard, card_id)
    if card is None or not card.card_number_enc:
        raise HTTPException(status_code=404, detail="No card number stored for this card")
    number = decrypt_card_number(card.card_number_enc)
    db.add(CardAccessLog(card_id=card_id, accessed_by=current_user.user_id))
    db.commit()
    return PaymentCardReveal(card_id=card_id, card_number=number)
