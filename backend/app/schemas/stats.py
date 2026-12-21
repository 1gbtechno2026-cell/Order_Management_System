from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class BreakdownItem(BaseModel):
    label: str
    # Distinct Order ID count - "how many orders". Kept alongside `qty` (units) since a
    # multi-item order (one Order ID, two products) is 1 order but 2+ units - the two numbers
    # genuinely differ and callers pick whichever question they're answering.
    count: int
    qty: int


class DashboardStats(BaseModel):
    total_orders: int
    total_quantity: int
    total_delivered_quantity: int
    total_order_value: Decimal
    # Quantity + Amount, not an order count - see get_dashboard_stats.
    b2b_quantity: int
    b2b_delivered_quantity: int
    b2b_amount: Decimal
    b2c_quantity: int
    b2c_delivered_quantity: int
    b2c_amount: Decimal
    manual_quantity: int
    automation_quantity: int
    orders_by_platform: list[BreakdownItem]
    orders_by_brand: list[BreakdownItem]
    orders_by_status: list[BreakdownItem]


class TrendPoint(BaseModel):
    date: date
    order_count: int
    quantity: int
    revenue: float
    status_counts: dict[str, int]


class MarketplaceRow(BaseModel):
    platform: str
    order_count: int
    quantity: int
    revenue: float
    delivered_count: int


class DashboardStatsV2(BaseModel):
    total_orders: int
    total_order_value: float
