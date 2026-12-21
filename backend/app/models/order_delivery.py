from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class OrderDeliveryUnit(Base):
    """One confirmed-delivered unit of an order, as reported by a flyer/tracking upload.

    An order for N pieces (`ordering_data.quantity`) is expected to eventually collect N of
    these - one per Tracking ID / Invoice No token that appeared in `shipment_refs` /
    `invoice_refs` at import time. They very often arrive split across several flyer files
    over several days, never all at once - that's why this is its own table (append-only,
    one row per physical unit) rather than a single counter column: a counter would have no
    way to tell "this flyer already told us about this exact unit" from "this is a new one",
    and would double-count on any re-upload or overlapping export.

    Delivered Qty for an order = COUNT(*) here for its ordering_id, capped at its quantity -
    see app/services/reports.py. The (ordering_id, ref_token) uniqueness is what makes
    applying the same flyer file twice a safe no-op.
    """

    __tablename__ = "order_delivery_unit"
    __table_args__ = (UniqueConstraint("ordering_id", "ref_token", name="uq_order_delivery_unit_ordering_ref"),)

    unit_id: Mapped[int] = mapped_column(primary_key=True)
    ordering_id: Mapped[int] = mapped_column(ForeignKey("ordering_data.ordering_id", ondelete="CASCADE"), nullable=False)
    ref_token: Mapped[str] = mapped_column(String(100), nullable=False)
    # How many physical units this ONE token (Tracking ID or Invoice No) actually covers - a
    # shipment of several pieces of the same product can travel under one Tracking ID/Invoice
    # No, reported via the flyer's own "Product Quantity" column. Defaults to 1 (one row = one
    # unit), which is what every row was assumed to mean before this column existed.
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    delivered_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
