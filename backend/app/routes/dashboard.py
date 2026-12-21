from datetime import date

from fastapi import APIRouter, Depends, Response
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.auth.roles import can_export, can_read
from app.database import get_db
from app.models.lookups import CustomerType, OrderStatus
from app.models.ordering_data import OrderingData
from app.models.platform import OrderingPlatform
from app.models.product import Brand
from app.schemas.stats import BreakdownItem, DashboardStats, DashboardStatsV2, MarketplaceRow, TrendPoint
from app.services.analytics import (
    card_breakdown,
    employee_breakdown,
    gst_breakdown,
    marketplace_comparison,
    orders_trend,
    product_breakdown,
)
from app.services.excel_export import export_card_spend_to_excel
from app.services.order_items import dashboard_stats_v2
from app.services.orders import OrderFilters, apply_filters, base_query, delivered_qty_row_expr

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


def _filters_from_query(
    date_from: date | None,
    date_to: date | None,
    platform_id: int | None,
    customer_type_id: int | None,
    order_status_id: int | None,
    order_source: str | None,
    brand_id: int | None = None,
    model_id: int | None = None,
) -> OrderFilters:
    return OrderFilters(
        date_from=date_from,
        date_to=date_to,
        platform_id=platform_id,
        customer_type_id=customer_type_id,
        order_status_id=order_status_id,
        order_source=order_source,
        brand_id=brand_id,
        model_id=model_id,
    )


@router.get("/stats", response_model=DashboardStats)
def get_dashboard_stats(
    date_from: date | None = None,
    date_to: date | None = None,
    platform_id: int | None = None,
    customer_type_id: int | None = None,
    order_status_id: int | None = None,
    order_source: str | None = None,
    brand_id: int | None = None,
    model_id: int | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_read),
):
    filters = _filters_from_query(
        date_from, date_to, platform_id, customer_type_id, order_status_id, order_source, brand_id, model_id
    )
    orders = apply_filters(base_query(db), filters)

    # One pass over the filtered rows for every scalar on the page (previously ~11 separate
    # scans, each re-applying the same filters). Conditional aggregation keeps each figure
    # identical to its old per-query definition. COUNT(DISTINCT order_id), not a row count:
    # one real order can be several rows (one Order ID, different products).
    # Delivered units follow the shared rule in delivered_qty_row_expr (full quantity once
    # "Delivered", confirmed flyer/tracking units while "Partially Delivered").
    is_b2b = CustomerType.customer_type == "B2B"
    is_b2c = CustomerType.customer_type == "B2C"
    delivered = delivered_qty_row_expr()
    qty, amount = OrderingData.quantity, OrderingData.total_amount

    def total_where(condition, column):
        return func.coalesce(func.sum(case((condition, column), else_=0)), 0)

    totals = (
        orders.join(OrderStatus, OrderingData.order_status_id == OrderStatus.status_id)
        .outerjoin(CustomerType, OrderingData.customer_type_id == CustomerType.customer_type_id)
        .with_entities(
            func.count(func.distinct(OrderingData.order_id)),
            func.coalesce(func.sum(qty), 0),
            func.coalesce(func.sum(amount), 0),
            func.coalesce(func.sum(delivered), 0),
            total_where(is_b2b, qty),
            total_where(is_b2b, amount),
            total_where(is_b2b, delivered),
            total_where(is_b2c, qty),
            total_where(is_b2c, amount),
            total_where(is_b2c, delivered),
            total_where(OrderingData.order_source == "Manual", qty),
            total_where(OrderingData.order_source == "Automation", qty),
        )
        .one()
    )
    (
        total_orders,
        total_quantity,
        total_order_value,
        total_delivered_quantity,
        b2b_quantity,
        b2b_amount,
        b2b_delivered_quantity,
        b2c_quantity,
        b2c_amount,
        b2c_delivered_quantity,
        manual_quantity,
        automation_quantity,
    ) = totals

    platform_rows = (
        apply_filters(base_query(db), filters)
        .join(OrderingPlatform, OrderingData.platform_id == OrderingPlatform.platform_id)
        .with_entities(
            OrderingPlatform.platform_name,
            func.count(func.distinct(OrderingData.order_id)),
            func.coalesce(func.sum(OrderingData.quantity), 0),
        )
        .group_by(OrderingPlatform.platform_name)
        .order_by(func.count(func.distinct(OrderingData.order_id)).desc())
        .all()
    )
    brand_rows = (
        apply_filters(base_query(db), filters)
        .with_entities(
            Brand.brand_name,
            func.count(func.distinct(OrderingData.order_id)),
            func.coalesce(func.sum(OrderingData.quantity), 0),
        )
        .group_by(Brand.brand_name)
        .order_by(func.count(func.distinct(OrderingData.order_id)).desc())
        .all()
    )
    status_rows = (
        apply_filters(base_query(db), filters)
        .join(OrderStatus, OrderingData.order_status_id == OrderStatus.status_id)
        .with_entities(
            OrderStatus.status_name,
            func.count(func.distinct(OrderingData.order_id)),
            func.coalesce(func.sum(OrderingData.quantity), 0),
        )
        .group_by(OrderStatus.status_name)
        .order_by(func.count(func.distinct(OrderingData.order_id)).desc())
        .all()
    )

    return DashboardStats(
        total_orders=total_orders,
        total_quantity=int(total_quantity or 0),
        total_delivered_quantity=int(total_delivered_quantity or 0),
        total_order_value=total_order_value or 0,
        b2b_quantity=int(b2b_quantity or 0),
        b2b_delivered_quantity=int(b2b_delivered_quantity or 0),
        b2b_amount=b2b_amount or 0,
        b2c_quantity=int(b2c_quantity or 0),
        b2c_delivered_quantity=int(b2c_delivered_quantity or 0),
        b2c_amount=b2c_amount or 0,
        manual_quantity=int(manual_quantity or 0),
        automation_quantity=int(automation_quantity or 0),
        orders_by_platform=[BreakdownItem(label=n, count=c, qty=int(q)) for n, c, q in platform_rows],
        orders_by_brand=[BreakdownItem(label=n, count=c, qty=int(q)) for n, c, q in brand_rows],
        orders_by_status=[BreakdownItem(label=n, count=c, qty=int(q)) for n, c, q in status_rows],
    )


@router.get("/stats-v2", response_model=DashboardStatsV2)
def get_dashboard_stats_v2(db: Session = Depends(get_db), _user=Depends(can_read)):
    """New, additive endpoint - Total Orders / Total Order Value (Effective) computed
    against the orders/order_items schema, excluding Cancelled/Returned line items. Does
    NOT replace GET /stats, which powers the live Dashboard page and still reads the old
    ordering_data table - see app/services/order_items.py::dashboard_stats_v2 for why."""
    return dashboard_stats_v2(db)


@router.get("/trend", response_model=list[TrendPoint])
def get_orders_trend(
    date_from: date | None = None,
    date_to: date | None = None,
    platform_id: int | None = None,
    customer_type_id: int | None = None,
    order_status_id: int | None = None,
    order_source: str | None = None,
    brand_id: int | None = None,
    model_id: int | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_read),
):
    """Per-day revenue/quantity/order_count plus a status breakdown - drives both the
    Revenue Trend and Order Performance charts."""
    filters = _filters_from_query(
        date_from, date_to, platform_id, customer_type_id, order_status_id, order_source, brand_id, model_id
    )
    return orders_trend(db, filters)


@router.get("/marketplace", response_model=list[MarketplaceRow])
def get_marketplace_comparison(
    date_from: date | None = None,
    date_to: date | None = None,
    platform_id: int | None = None,
    customer_type_id: int | None = None,
    order_status_id: int | None = None,
    order_source: str | None = None,
    brand_id: int | None = None,
    model_id: int | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_read),
):
    """Orders/Revenue/Delivered per Platform, for the Marketplace comparison chart."""
    filters = _filters_from_query(
        date_from, date_to, platform_id, customer_type_id, order_status_id, order_source, brand_id, model_id
    )
    return marketplace_comparison(db, filters)


@router.get("/breakdown/products")
def get_product_breakdown(
    date_from: date | None = None,
    date_to: date | None = None,
    platform_id: int | None = None,
    customer_type_id: int | None = None,
    order_status_id: int | None = None,
    order_source: str | None = None,
    brand_id: int | None = None,
    model_id: int | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_read),
):
    """Brand > Model > Variant/Color, each level summed - drives the Products drill-down
    (and the Top Products / Orders by Brand charts, flattened client-side)."""
    filters = _filters_from_query(
        date_from, date_to, platform_id, customer_type_id, order_status_id, order_source, brand_id, model_id
    )
    return product_breakdown(db, filters)


@router.get("/breakdown/gst")
def get_gst_breakdown(
    date_from: date | None = None,
    date_to: date | None = None,
    platform_id: int | None = None,
    customer_type_id: int | None = None,
    order_status_id: int | None = None,
    order_source: str | None = None,
    brand_id: int | None = None,
    model_id: int | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_read),
):
    """Billing Party (with GST No./Code/Pincode) > Model - which parties bought what."""
    filters = _filters_from_query(
        date_from, date_to, platform_id, customer_type_id, order_status_id, order_source, brand_id, model_id
    )
    return gst_breakdown(db, filters)


@router.get("/breakdown/employees")
def get_employee_breakdown(
    date_from: date | None = None,
    date_to: date | None = None,
    platform_id: int | None = None,
    customer_type_id: int | None = None,
    order_status_id: int | None = None,
    order_source: str | None = None,
    brand_id: int | None = None,
    model_id: int | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_read),
):
    """Person (Ordered By) > Status - how many Order IDs and how much quantity each
    person has placed."""
    filters = _filters_from_query(
        date_from, date_to, platform_id, customer_type_id, order_status_id, order_source, brand_id, model_id
    )
    return employee_breakdown(db, filters)


@router.get("/breakdown/cards")
def get_card_breakdown(
    date_from: date | None = None,
    date_to: date | None = None,
    platform_id: int | None = None,
    customer_type_id: int | None = None,
    order_status_id: int | None = None,
    order_source: str | None = None,
    brand_id: int | None = None,
    model_id: int | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_read),
):
    """Bank > Parent Card > Child Card spend tree - a parent's own number already rolls up
    everything charged to its children."""
    filters = _filters_from_query(
        date_from, date_to, platform_id, customer_type_id, order_status_id, order_source, brand_id, model_id
    )
    return card_breakdown(db, filters)


@router.get("/breakdown/cards/export")
def export_card_breakdown(
    date_from: date | None = None,
    date_to: date | None = None,
    platform_id: int | None = None,
    customer_type_id: int | None = None,
    order_status_id: int | None = None,
    order_source: str | None = None,
    brand_id: int | None = None,
    model_id: int | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_export),
):
    filters = _filters_from_query(
        date_from, date_to, platform_id, customer_type_id, order_status_id, order_source, brand_id, model_id
    )
    content = export_card_spend_to_excel(db, filters)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=card_spend_report.xlsx"},
    )
