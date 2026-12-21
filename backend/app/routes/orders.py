from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, contains_eager, selectinload

from app.auth.deps import get_current_user
from app.auth.roles import can_delete_orders, can_read, can_write_orders
from app.database import get_db
from app.models.lookups import OrderStatus
from app.models.ordering_data import OrderingData
from app.models.payment_card import PaymentCard
from app.models.product import ProductModel, ProductVariant
from app.models.user import User
from app.schemas.common import Page
from app.schemas.ordering_data import OrderCreate, OrderRead, OrderTotals, OrderUpdate
from app.services.orders import OrderFilters, apply_filters, base_query

router = APIRouter(prefix="/api/orders", tags=["orders"])


def _default_status_id(db: Session) -> int:
    placed = db.query(OrderStatus).filter(OrderStatus.status_name == "Placed").first()
    if placed is None:
        raise HTTPException(status_code=500, detail="Order status 'Placed' is not configured - run the seed script")
    return placed.status_id


def _to_read(order: OrderingData, ordered_by_names: dict[int, str]) -> OrderRead:
    read = OrderRead.model_validate(order)
    read.platform_name = order.platform.platform_name if order.platform else None
    read.brand_name = order.variant.model.brand.brand_name if order.variant else None
    read.model_name = order.variant.model.model_name if order.variant else None
    read.variant_spec = order.variant.variant_spec if order.variant else None
    read.color = order.variant.color if order.variant else None
    read.customer_type_name = order.customer_type.customer_type if order.customer_type else None
    read.order_status_name = order.order_status.status_name if order.order_status else None
    read.ordered_by_name = ordered_by_names.get(order.ordered_by)
    read.company_name = order.company.company_name if order.company else None
    read.bank_name = order.bank.bank_name if order.bank else None
    return read


def _apply_fund_fields(db: Session, data: dict) -> dict:
    """A Card payment's Company/Bank always come from the selected card, never from the
    submitted payload - the card is the single source of truth for which company/bank it
    belongs to (see Master Data > Payment Cards), so an order can't silently record a
    mismatched one. For any other payment method the submitted company_id/bank_id (if any)
    are used as-is."""
    card_id = data.get("card_id")
    if card_id:
        card = db.get(PaymentCard, card_id)
        if card is None:
            raise HTTPException(status_code=400, detail="Selected payment card does not exist")
        data["company_id"] = card.company_id
        data["bank_id"] = card.bank_id
    return data


def _load_ordered_by_names(db: Session, orders: list[OrderingData]) -> dict[int, str]:
    ids = {o.ordered_by for o in orders}
    if not ids:
        return {}
    rows = db.query(User.user_id, User.name).filter(User.user_id.in_(ids)).all()
    return dict(rows)


@router.get("", response_model=Page[OrderRead])
def list_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    date_from: date | None = None,
    date_to: date | None = None,
    platform_id: int | None = None,
    customer_type_id: int | None = None,
    brand_id: int | None = None,
    model_id: int | None = None,
    variant_id: int | None = None,
    order_status_id: int | None = None,
    order_source: str | None = None,
    card_id: int | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_read),
):
    filters = OrderFilters(
        date_from=date_from,
        date_to=date_to,
        platform_id=platform_id,
        customer_type_id=customer_type_id,
        brand_id=brand_id,
        model_id=model_id,
        variant_id=variant_id,
        order_status_id=order_status_id,
        order_source=order_source,
        card_id=card_id,
        search=search,
    )
    query = base_query(db).options(
        contains_eager(OrderingData.variant).contains_eager(ProductVariant.model).contains_eager(ProductModel.brand),
        selectinload(OrderingData.platform),
        selectinload(OrderingData.customer_type),
        selectinload(OrderingData.order_status),
        selectinload(OrderingData.company),
        selectinload(OrderingData.bank),
    )
    query = apply_filters(query, filters)
    total = query.count()
    items = (
        query.order_by(OrderingData.order_date.desc(), OrderingData.ordering_id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    names = _load_ordered_by_names(db, items)
    pages = max(1, (total + page_size - 1) // page_size)
    return Page(items=[_to_read(o, names) for o in items], total=total, page=page, page_size=page_size, pages=pages)


@router.get("/totals", response_model=OrderTotals)
def get_order_totals(
    date_from: date | None = None,
    date_to: date | None = None,
    platform_id: int | None = None,
    customer_type_id: int | None = None,
    brand_id: int | None = None,
    model_id: int | None = None,
    variant_id: int | None = None,
    order_status_id: int | None = None,
    order_source: str | None = None,
    card_id: int | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_read),
):
    """Sums across every order matching these filters, not just one page of them - the same
    filters list_orders takes, kept as a separate lightweight call rather than folding into
    Page[OrderRead] (which every other list endpoint also shares, and has no notion of a
    quantity/amount total)."""
    filters = OrderFilters(
        date_from=date_from,
        date_to=date_to,
        platform_id=platform_id,
        customer_type_id=customer_type_id,
        brand_id=brand_id,
        model_id=model_id,
        variant_id=variant_id,
        order_status_id=order_status_id,
        order_source=order_source,
        card_id=card_id,
        search=search,
    )
    query = apply_filters(base_query(db), filters)
    total_orders, total_quantity, total_amount = query.with_entities(
        func.count(OrderingData.ordering_id),
        func.coalesce(func.sum(OrderingData.quantity), 0),
        func.coalesce(func.sum(OrderingData.total_amount), 0),
    ).first()
    return OrderTotals(total_orders=total_orders, total_quantity=total_quantity, total_amount=total_amount)


@router.get("/{ordering_id}", response_model=OrderRead)
def get_order(ordering_id: int, db: Session = Depends(get_db), _user=Depends(can_read)):
    order = (
        base_query(db)
        .options(
            contains_eager(OrderingData.variant)
            .contains_eager(ProductVariant.model)
            .contains_eager(ProductModel.brand),
            selectinload(OrderingData.platform),
            selectinload(OrderingData.customer_type),
            selectinload(OrderingData.order_status),
        )
        .filter(OrderingData.ordering_id == ordering_id)
        .first()
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Not found")
    names = _load_ordered_by_names(db, [order])
    return _to_read(order, names)


@router.post("", response_model=OrderRead, status_code=201)
def create_order(
    payload: OrderCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(can_write_orders),
):
    data = payload.model_dump()
    data["order_status_id"] = data["order_status_id"] or _default_status_id(db)
    data["unit_price"] = data["total_amount"] / data["quantity"]
    data = _apply_fund_fields(db, data)
    order = OrderingData(**data, created_by=current_user.user_id)
    db.add(order)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Could not save the order - this Order ID already has this exact product on it "
            "(a second, different product under the same Order ID is fine), and check that all "
            "referenced platform/variant/status ids exist",
        ) from exc
    db.refresh(order)
    return get_order(order.ordering_id, db=db, _user=current_user)


@router.put("/{ordering_id}", response_model=OrderRead)
def update_order(
    ordering_id: int,
    payload: OrderUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(can_write_orders),
):
    order = db.get(OrderingData, ordering_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Not found")
    data = payload.model_dump(exclude_unset=True)
    if "card_id" in data:
        data = _apply_fund_fields(db, data)
    for key, value in data.items():
        setattr(order, key, value)
    if "quantity" in data or "total_amount" in data:
        order.unit_price = order.total_amount / order.quantity
    order.updated_by = current_user.user_id
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail="Could not save changes - check referenced ids") from exc
    return get_order(ordering_id, db=db, _user=current_user)


@router.delete("/{ordering_id}", status_code=204)
def delete_order(ordering_id: int, db: Session = Depends(get_db), _user=Depends(can_delete_orders)):
    order = db.get(OrderingData, ordering_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Not found")
    db.delete(order)
    db.commit()
    return None
