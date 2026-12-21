from dataclasses import dataclass
from datetime import date

from sqlalchemy import case, func, select
from sqlalchemy.orm import Query, Session, aliased

from app.models.lookups import OrderStatus
from app.models.order_delivery import OrderDeliveryUnit
from app.models.ordering_data import OrderingData
from app.models.product import Brand, ProductModel, ProductVariant


@dataclass
class OrderFilters:
    date_from: date | None = None
    date_to: date | None = None
    platform_id: int | None = None
    customer_type_id: int | None = None
    brand_id: int | None = None
    model_id: int | None = None
    variant_id: int | None = None
    order_status_id: int | None = None
    order_source: str | None = None
    card_id: int | None = None
    search: str | None = None


def base_query(db: Session) -> Query:
    """Orders joined to the product chain, so brand/model filters and display names
    don't need a second round trip per row."""
    return (
        db.query(OrderingData)
        .join(ProductVariant, OrderingData.variant_id == ProductVariant.variant_id)
        .join(ProductModel, ProductVariant.model_id == ProductModel.model_id)
        .join(Brand, ProductModel.brand_id == Brand.brand_id)
    )


def apply_filters(query: Query, f: OrderFilters) -> Query:
    if f.date_from:
        query = query.filter(OrderingData.order_date >= f.date_from)
    if f.date_to:
        query = query.filter(OrderingData.order_date <= f.date_to)
    if f.platform_id:
        query = query.filter(OrderingData.platform_id == f.platform_id)
    if f.customer_type_id:
        query = query.filter(OrderingData.customer_type_id == f.customer_type_id)
    if f.brand_id:
        query = query.filter(Brand.brand_id == f.brand_id)
    if f.model_id:
        query = query.filter(ProductModel.model_id == f.model_id)
    if f.variant_id:
        query = query.filter(OrderingData.variant_id == f.variant_id)
    if f.order_status_id:
        query = query.filter(OrderingData.order_status_id == f.order_status_id)
    if f.order_source:
        query = query.filter(OrderingData.order_source == f.order_source)
    if f.card_id:
        query = query.filter(OrderingData.card_id == f.card_id)
    if f.search:
        like = f"%{f.search}%"
        query = query.filter(OrderingData.order_id.ilike(like))
    return query


def _delivered_qty_per_row(confirmed_units):
    return case(
        (OrderStatus.status_name == "Delivered", OrderingData.quantity),
        (OrderStatus.status_name == "Partially Delivered", func.least(confirmed_units, OrderingData.quantity)),
        else_=0,
    )


def delivered_qty_row_expr():
    """Per-row delivered quantity (un-aggregated), for callers that need to sum it under
    their own CASE conditions in a single pass - e.g. the dashboard's B2B/B2C split.
    Requires the query to be joined to OrderStatus, like delivered_qty_expr."""
    confirmed_units = (
        select(func.coalesce(func.sum(OrderDeliveryUnit.quantity), 0))
        .where(OrderDeliveryUnit.ordering_id == OrderingData.ordering_id)
        .correlate(OrderingData)
        .scalar_subquery()
    )
    return _delivered_qty_per_row(confirmed_units)


def delivered_qty_expr():
    """Delivered unit QUANTITY: the order's full quantity once Status is "Delivered", OR,
    while Status is "Partially Delivered", however many units a flyer/tracking upload has
    actually confirmed so far (order_delivery_unit) - never more than the order's own
    quantity. Shared across the Monthly Summary report and the Dashboard so "delivered"
    never means something different depending which screen you're looking at. Requires the
    caller's query to already be joined to OrderStatus."""
    confirmed_units = (
        select(func.coalesce(func.sum(OrderDeliveryUnit.quantity), 0))
        .where(OrderDeliveryUnit.ordering_id == OrderingData.ordering_id)
        .correlate(OrderingData)
        .scalar_subquery()
    )
    return func.coalesce(func.sum(_delivered_qty_per_row(confirmed_units)), 0)
