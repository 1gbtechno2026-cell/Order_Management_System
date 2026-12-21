from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CustomerTypeBase(BaseModel):
    customer_type: str
    status: bool = True


class CustomerTypeCreate(CustomerTypeBase):
    pass


class CustomerTypeUpdate(BaseModel):
    customer_type: str | None = None
    status: bool | None = None


class CustomerTypeRead(CustomerTypeBase):
    model_config = ConfigDict(from_attributes=True)
    customer_type_id: int


class BillingPartyBase(BaseModel):
    gst_name: str
    gst_no: str | None = None
    billing_code: str | None = None
    pincode: str | None = None
    state: str | None = None
    city: str | None = None
    status: bool = True


class BillingPartyCreate(BillingPartyBase):
    pass


class BillingPartyUpdate(BaseModel):
    gst_name: str | None = None
    gst_no: str | None = None
    billing_code: str | None = None
    pincode: str | None = None
    state: str | None = None
    city: str | None = None
    status: bool | None = None


class BillingPartyRead(BillingPartyBase):
    model_config = ConfigDict(from_attributes=True)
    billing_party_id: int
    created_at: datetime
    updated_at: datetime


class PaymentMethodBase(BaseModel):
    method_name: str
    status: bool = True


class PaymentMethodCreate(PaymentMethodBase):
    pass


class PaymentMethodUpdate(BaseModel):
    method_name: str | None = None
    status: bool | None = None


class PaymentMethodRead(PaymentMethodBase):
    model_config = ConfigDict(from_attributes=True)
    payment_method_id: int


class OrderStatusBase(BaseModel):
    status_name: str
    sort_order: int | None = None
    status: bool = True


class OrderStatusCreate(OrderStatusBase):
    pass


class OrderStatusUpdate(BaseModel):
    status_name: str | None = None
    sort_order: int | None = None
    status: bool | None = None


class OrderStatusRead(OrderStatusBase):
    model_config = ConfigDict(from_attributes=True)
    status_id: int
