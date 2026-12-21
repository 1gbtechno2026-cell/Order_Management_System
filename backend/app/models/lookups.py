from sqlalchemy import Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.mixins import TimestampMixin


class CustomerType(Base):
    __tablename__ = "customer_type"

    customer_type_id: Mapped[int] = mapped_column(primary_key=True)
    customer_type: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    status: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class BillingParty(Base, TimestampMixin):
    __tablename__ = "billing_party"

    billing_party_id: Mapped[int] = mapped_column(primary_key=True)
    gst_no: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)
    gst_name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Short code so an order file can reference this party without repeating its GST
    # No./Name - see app/services/sku.py / code_generator.py.
    billing_code: Mapped[str | None] = mapped_column(String(30), unique=True, nullable=True, index=True)
    # This party's registered/delivery pincode - orders referencing it via Code inherit
    # this unless the order gives its own Pincode explicitly.
    pincode: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # State/City feed the billing code generator (state+city abbreviation) - also useful
    # party detail on their own, independent of code generation.
    state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class PaymentMethod(Base):
    __tablename__ = "payment_method"

    payment_method_id: Mapped[int] = mapped_column(primary_key=True)
    method_name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    status: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class OrderStatus(Base):
    __tablename__ = "order_status"

    status_id: Mapped[int] = mapped_column(primary_key=True)
    status_name: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    sort_order: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
