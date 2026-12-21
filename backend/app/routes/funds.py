from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.auth.roles import can_delete_orders, can_export, can_import, can_read, can_write_orders
from app.database import get_db
from app.models.funds import Bank, InwardFund
from app.models.payment_card import PaymentCard
from app.models.user import User
from app.schemas.common import Page
from app.schemas.funds import (
    FundCompanyNode,
    FundLedgerRow,
    FundStatementCompanyNode,
    InwardFundCreate,
    InwardFundRead,
    InwardFundUpdate,
)
from app.schemas.imports import FundImportConfirmResult, FundImportPreview
from app.services.analytics import fund_balance_breakdown, monthly_fund_statement
from app.services.excel_export import export_fund_balance_to_excel, export_fund_statement_to_excel
from app.services.excel_templates import build_fund_import_template
from app.services.fund_import import confirm_fund_import, preview_fund_import
from app.services.order_items import fund_balance_v2
from app.utils.uploads import read_upload_within_limit

router = APIRouter(prefix="/api/funds", tags=["funds"])

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _to_read(entry: InwardFund) -> InwardFundRead:
    read = InwardFundRead.model_validate(entry)
    read.company_name = entry.company.company_name if entry.company else None
    read.bank_name = entry.bank.bank_name if entry.bank else None
    read.method_name = entry.payment_method.method_name if entry.payment_method else None
    read.card_label = entry.card.card_label if entry.card else None
    return read


def _apply_card_override(db: Session, data: dict) -> dict:
    """When a Card is named, its own Bank/Company win over whatever this row's own say -
    the same rule Orders already follows for a Card payment. `data` is mutated in place and
    also returned, for use in both create (full payload) and update (partial payload)."""
    card_id = data.get("card_id")
    if card_id:
        card = db.get(PaymentCard, card_id)
        if card is None:
            raise HTTPException(status_code=400, detail="That card doesn't exist")
        if card.bank_id:
            data["bank_id"] = card.bank_id
        if card.company_id:
            data["company_id"] = card.company_id
    return data


# ICICI and INDUSIND pool every card's deposit into one shared balance (see
# PaymentCard.is_floater) - a deposit entered there with no card at all becomes a
# "No Card Recorded" bucket that the per-card Fund Balance view can't show money for
# correctly (its Inward/Balance columns are hidden bank-wide, assuming every row there is a
# real floater card's own, always-zero figures - see FundBalanceTree.jsx). Requiring a card
# up front for these two banks is cheaper than ever reconciling that bucket again later.
POOLED_BANK_NAMES = {"ICICI", "INDUSIND"}


def _require_card_for_pooled_bank(db: Session, data: dict, existing: InwardFund | None) -> None:
    touches_relevant_field = "bank_id" in data or "card_id" in data
    if existing is not None and not touches_relevant_field:
        return  # an edit that touches neither field shouldn't re-litigate an older entry
    bank_id = data.get("bank_id", existing.bank_id if existing else None)
    card_id = data.get("card_id", existing.card_id if existing else None)
    if card_id or bank_id is None:
        return
    bank = db.get(Bank, bank_id)
    if bank and bank.bank_name in POOLED_BANK_NAMES:
        raise HTTPException(
            status_code=400,
            detail=f"A Parent Card is required for {bank.bank_name} deposits - pick which card this topped up.",
        )


# --- static routes first: /balance, /import/*, /export must be registered before the
# dynamic /{inward_id} route below, or FastAPI would match them as an id path parameter.


@router.get("/balance", response_model=list[FundCompanyNode])
def get_fund_balance(
    date_from: date | None = None,
    date_to: date | None = None,
    as_of_date: date | None = None,
    order_source: str | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_read),
):
    return fund_balance_breakdown(
        db, as_of_date=as_of_date, date_from=date_from, date_to=date_to, order_source=order_source
    )


@router.get("/ledger", response_model=list[FundLedgerRow])
def get_fund_ledger(as_of_date: date | None = None, db: Session = Depends(get_db), _user=Depends(can_read)):
    """Company + Bank treasury reconciliation computed against the new orders/order_items
    schema (Phase 2) - see app/services/order_items.py::fund_balance_v2. This is a new,
    additive endpoint alongside /balance (which still reads the old ordering_data table);
    it does not replace it. Returns [] rather than erroring for a company/bank with
    deposits but no spend yet, or vice versa - both sides are aggregated independently and
    merged, so one being absent just leaves that side at 0."""
    return fund_balance_v2(db, as_of_date)


@router.get("/balance/export")
def export_fund_balance(
    date_from: date | None = None,
    date_to: date | None = None,
    as_of_date: date | None = None,
    order_source: str | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_export),
):
    content = export_fund_balance_to_excel(
        db, as_of_date=as_of_date, date_from=date_from, date_to=date_to, order_source=order_source
    )
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": "attachment; filename=fund_balance_report.xlsx"},
    )


@router.get("/statement", response_model=list[FundStatementCompanyNode])
def get_fund_statement(
    month: str, order_source: str | None = None, db: Session = Depends(get_db), _user=Depends(can_read)
):
    """Opening Balance / Inward / Consumed / Refunded / Closing Balance for one calendar
    month (`month` is 'YYYY-MM') - see app/services/analytics.py::monthly_fund_statement for
    why "opening" needs no manual carry-forward once a bucket's very first Opening Balance
    entry has been recorded under Funds > Ledger."""
    try:
        return monthly_fund_statement(db, month, order_source=order_source)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/statement/export")
def export_fund_statement(
    month: str, order_source: str | None = None, db: Session = Depends(get_db), _user=Depends(can_export)
):
    try:
        content = export_fund_statement_to_excel(db, month, order_source=order_source)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename=fund_statement_{month}.xlsx"},
    )


@router.get("/import/template")
def download_fund_import_template(db: Session = Depends(get_db), _user=Depends(can_import)):
    return Response(
        content=build_fund_import_template(db),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": "attachment; filename=inward_funds_import_template.xlsx"},
    )


@router.post("/import/preview", response_model=FundImportPreview)
async def preview_fund_import_route(
    file: UploadFile = File(...), db: Session = Depends(get_db), _user=Depends(can_import)
):
    content = await read_upload_within_limit(file)
    try:
        result = preview_fund_import(db, content)
    except Exception as exc:  # malformed file, unreadable sheet, etc.
        raise HTTPException(status_code=400, detail=f"Could not read this file: {exc}") from exc
    return FundImportPreview(**result)


@router.post("/import/confirm", response_model=FundImportConfirmResult)
def confirm_fund_import_route(
    import_token: str = Form(...), db: Session = Depends(get_db), current_user: User = Depends(can_import)
):
    try:
        result = confirm_fund_import(db, import_token, current_user.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FundImportConfirmResult(**result)


# --- ledger CRUD ---


@router.get("", response_model=Page[InwardFundRead])
def list_inward_funds(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    company_id: int | None = None,
    bank_id: int | None = None,
    payment_method_id: int | None = None,
    card_id: int | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_read),
):
    query = db.query(InwardFund).options(
        selectinload(InwardFund.company),
        selectinload(InwardFund.bank),
        selectinload(InwardFund.payment_method),
        selectinload(InwardFund.card),
    )
    if company_id:
        query = query.filter(InwardFund.company_id == company_id)
    if bank_id:
        query = query.filter(InwardFund.bank_id == bank_id)
    if payment_method_id:
        query = query.filter(InwardFund.payment_method_id == payment_method_id)
    if card_id:
        query = query.filter(InwardFund.card_id == card_id)
    total = query.count()
    items = (
        query.order_by(InwardFund.fund_date.desc(), InwardFund.inward_id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    pages = max(1, (total + page_size - 1) // page_size)
    return Page(items=[_to_read(i) for i in items], total=total, page=page, page_size=page_size, pages=pages)


@router.post("", response_model=InwardFundRead, status_code=201)
def create_inward_fund(
    payload: InwardFundCreate, db: Session = Depends(get_db), current_user: User = Depends(can_write_orders)
):
    data = _apply_card_override(db, payload.model_dump())
    _require_card_for_pooled_bank(db, data, existing=None)
    entry = InwardFund(**data, created_by=current_user.user_id)
    db.add(entry)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail="Could not save - check the referenced Company/Bank/Payment Mode") from exc
    db.refresh(entry)
    return _to_read(entry)


@router.put("/{inward_id}", response_model=InwardFundRead)
def update_inward_fund(
    inward_id: int, payload: InwardFundUpdate, db: Session = Depends(get_db), _user=Depends(can_write_orders)
):
    entry = db.get(InwardFund, inward_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Not found")
    data = _apply_card_override(db, payload.model_dump(exclude_unset=True))
    _require_card_for_pooled_bank(db, data, existing=entry)
    for key, value in data.items():
        setattr(entry, key, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail="Could not save - check the referenced Company/Bank/Payment Mode") from exc
    db.refresh(entry)
    return _to_read(entry)


@router.delete("/{inward_id}", status_code=204)
def delete_inward_fund(inward_id: int, db: Session = Depends(get_db), _user=Depends(can_delete_orders)):
    """Hard delete, unlike master-data disable - a fund entry is a ledger correction, not
    a reusable reference record, so there's nothing to preserve once it's wrong."""
    entry = db.get(InwardFund, inward_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Not found")
    db.delete(entry)
    db.commit()
    return None
