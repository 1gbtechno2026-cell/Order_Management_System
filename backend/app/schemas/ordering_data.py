from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, model_validator


# --- lightweight nested refs, so the orders table can show names without extra requests ---

class RefName(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str


class VariantRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    variant_id: int
    variant_spec: str
    color: str
    model_name: str
    brand_name: str


class OrderBase(BaseModel):
    order_id: str
    platform_id: int
    platform_account_id: int | None = None
    variant_id: int
    customer_type_id: int | None = None
    billing_party_id: int | None = None
    payment_method_id: int | None = None
    card_id: int | None = None
    # Which Company/Bank this payment drew from - required only when payment_method isn't
    # COD (see app/services/lookup_resolver.py::resolve_company_by_name /
    # resolve_bank_by_name for why). For Card payments these are derived server-side from
    # the selected card and any value submitted here is ignored - see create_order/
    # update_order in app/routes/orders.py.
    company_id: int | None = None
    bank_id: int | None = None
    order_status_id: int | None = None  # defaults to "Placed" if omitted
    ordered_by: int
    quantity: int
    # The order's total for this line - unit price is derived (total / quantity), not
    # entered directly, matching how the Excel import works.
    total_amount: Decimal
    pincode: str | None = None
    order_date: date
    order_source: str = "Manual"
    remarks: str | None = None

    @model_validator(mode="after")
    def check_quantity(self):
        if self.quantity <= 0:
            raise ValueError("quantity must be greater than 0")
        if self.total_amount < 0:
            raise ValueError("total_amount cannot be negative")
        if self.order_source not in ("Manual", "Automation"):
            raise ValueError("order_source must be 'Manual' or 'Automation'")
        return self


class OrderCreate(OrderBase):
    pass


class OrderUpdate(BaseModel):
    order_id: str | None = None
    platform_id: int | None = None
    platform_account_id: int | None = None
    variant_id: int | None = None
    customer_type_id: int | None = None
    billing_party_id: int | None = None
    payment_method_id: int | None = None
    card_id: int | None = None
    company_id: int | None = None
    bank_id: int | None = None
    order_status_id: int | None = None
    quantity: int | None = None
    total_amount: Decimal | None = None
    pincode: str | None = None
    order_date: date | None = None
    order_source: str | None = None
    remarks: str | None = None

    @model_validator(mode="after")
    def check_values(self):
        # Mirrors OrderBase: without this a PUT with quantity=0 reaches the
        # total_amount / quantity division in update_order and returns a 500.
        if self.quantity is not None and self.quantity <= 0:
            raise ValueError("quantity must be greater than 0")
        if self.total_amount is not None and self.total_amount < 0:
            raise ValueError("total_amount cannot be negative")
        if self.order_source is not None and self.order_source not in ("Manual", "Automation"):
            raise ValueError("order_source must be 'Manual' or 'Automation'")
        return self


class OrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    ordering_id: int
    order_id: str
    platform_id: int
    platform_account_id: int | None
    variant_id: int
    customer_type_id: int | None
    billing_party_id: int | None
    payment_method_id: int | None
    card_id: int | None
    company_id: int | None
    bank_id: int | None
    order_status_id: int
    ordered_by: int
    created_by: int
    updated_by: int | None
    quantity: int
    unit_price: Decimal
    total_amount: Decimal
    pincode: str | None
    order_date: date
    order_source: str
    remarks: str | None
    # Courier Tracking ID(s) / Invoice No(s) - space-separated, one token per physical unit.
    # Filled in either by the order import itself, or accumulated by a later Flyer/Tracking
    # Update import (see app/services/excel_flyer_import.py::confirm_flyer_import).
    shipment_refs: str | None
    invoice_refs: str | None
    created_at: datetime
    updated_at: datetime

    # display-friendly names, filled in by the route (not a DB relationship walk per row)
    platform_name: str | None = None
    brand_name: str | None = None
    model_name: str | None = None
    variant_spec: str | None = None
    color: str | None = None
    customer_type_name: str | None = None
    order_status_name: str | None = None
    ordered_by_name: str | None = None
    company_name: str | None = None
    bank_name: str | None = None


class OrderTotals(BaseModel):
    """Sums across every order matching the current filters - not just the current page -
    so a filtered Orders list can show "how many units/how much value" for the whole result
    set without paging through it by hand."""

    total_orders: int
    total_quantity: int
    total_amount: Decimal


class StatusUpdateRow(BaseModel):
    order_id: str
    status_name: str
