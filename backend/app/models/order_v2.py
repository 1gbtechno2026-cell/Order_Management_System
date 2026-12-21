"""ORM models for the Header/Line-Item schema (orders / order_items /
order_item_shipments) created by backend/scripts/migrate_order_line_items.sql,
migrate_add_shipment_and_item_status.sql, migrate_shipment_events_and_partial_delivery.sql,
and migrate_partial_cancellation.sql.

Phase-2-only: nothing in the running app reads or writes these tables yet -
the live routes/services still use OrderingData (app/models/ordering_data.py).
These models exist so standalone scripts (like the flyer reconciliation
script) can use the ORM instead of raw SQL, ahead of the full application
cutover.
"""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, ForeignKey, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin


class Order(Base, TimestampMixin):
    __tablename__ = "orders"

    order_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    order_source: Mapped[str] = mapped_column(String(12), nullable=False)
    total_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    pincode: Mapped[str | None] = mapped_column(String(10), nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    platform_id: Mapped[int] = mapped_column(ForeignKey("ordering_platform.platform_id"), nullable=False)
    platform_account_id: Mapped[int | None] = mapped_column(ForeignKey("platform_account.account_id"), nullable=True)
    customer_type_id: Mapped[int | None] = mapped_column(ForeignKey("customer_type.customer_type_id"), nullable=True)
    billing_party_id: Mapped[int | None] = mapped_column(ForeignKey("billing_party.billing_party_id"), nullable=True)
    payment_method_id: Mapped[int | None] = mapped_column(ForeignKey("payment_method.payment_method_id"), nullable=True)
    card_id: Mapped[int | None] = mapped_column(ForeignKey("payment_card.card_id"), nullable=True)
    order_status_id: Mapped[int] = mapped_column(ForeignKey("order_status.status_id"), nullable=False)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("company.company_id"), nullable=True)
    bank_id: Mapped[int | None] = mapped_column(ForeignKey("bank.bank_id"), nullable=True)
    ordered_by: Mapped[int] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.user_id"), nullable=True)

    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    items: Mapped[list["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id", ondelete="CASCADE"), nullable=False)
    variant_id: Mapped[int] = mapped_column(ForeignKey("product_variant.variant_id"), nullable=False)
    quantity: Mapped[int] = mapped_column(nullable=False)
    unit_price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    line_total: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    item_status_id: Mapped[int] = mapped_column(ForeignKey("order_status.status_id"), nullable=False)
    # Maintained by the trg_sync_order_item_delivery DB trigger from
    # order_item_shipments - never set directly by application code.
    delivered_quantity: Mapped[int] = mapped_column(nullable=False, default=0)
    # NULL on the original ("root") line; set on a line split off from another line
    # by a partial cancellation (see app/services/order_items.py::cancel_partial_quantity).
    # UNIQUE(order_id, variant_id) only applies to root lines - see
    # migrate_partial_cancellation.sql for why.
    parent_item_id: Mapped[int | None] = mapped_column(ForeignKey("order_items.id", ondelete="CASCADE"), nullable=True)

    order: Mapped["Order"] = relationship(back_populates="items")
    variant = relationship("ProductVariant")
    shipments: Mapped[list["OrderItemShipment"]] = relationship(back_populates="order_item", cascade="all, delete-orphan")
    parent_item: Mapped["OrderItem | None"] = relationship(remote_side=[id])


class OrderItemShipment(Base):
    __tablename__ = "order_item_shipments"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_item_id: Mapped[int] = mapped_column(ForeignKey("order_items.id", ondelete="CASCADE"), nullable=False)
    # The idempotency key - one row per real-world flyer entry, ever.
    flyer_reference_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    tracking_id: Mapped[str] = mapped_column(String(100), nullable=False)
    invoice_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    delivered_quantity: Mapped[int] = mapped_column(nullable=False)
    delivered_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # server_default (not a Python-side default) so an unset attribute is
    # left out of the INSERT entirely and the DB's own DEFAULT now() fires -
    # a Python-side default would work too, but this stays truthful to the
    # fact the DB already owns this default (see migrate_shipment_events_
    # and_partial_delivery.sql).
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())

    order_item: Mapped["OrderItem"] = relationship(back_populates="shipments")
