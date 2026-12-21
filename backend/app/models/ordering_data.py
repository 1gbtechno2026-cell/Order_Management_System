from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin


class OrderingData(Base, TimestampMixin):
    __tablename__ = "ordering_data"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_ordering_data_quantity_positive"),
        CheckConstraint("order_source IN ('Manual', 'Automation')", name="ck_ordering_data_source"),
        # One row per PRODUCT per order, not one row per order - a real order can contain
        # more than one product (same Order ID, different Model Code). The same Order ID +
        # the same product is still rejected as a real duplicate; see
        # scripts/migrate_relax_order_id_unique.sql for the migration that introduced this.
        # order_status_id joined the key in a later migration (see
        # scripts/migrate_relax_order_status_unique.sql) so one product on one order can be
        # split across several rows when it's partially Delivered/Cancelled/Intransit - e.g.
        # 5 units ordered, 3 Delivered + 2 Cancelled is two rows, same order_id + variant_id,
        # different order_status_id. The same order_id + variant_id + status is still
        # rejected as a real duplicate.
        UniqueConstraint("order_id", "variant_id", "order_status_id", name="uq_ordering_data_order_variant_status"),
        Index("ix_ordering_data_order_date", "order_date"),
        Index("ix_ordering_data_platform_id", "platform_id"),
        Index("ix_ordering_data_variant_id", "variant_id"),
        Index("ix_ordering_data_order_status_id", "order_status_id"),
        Index("ix_ordering_data_customer_type_id", "customer_type_id"),
    )

    ordering_id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(String(100), nullable=False)

    platform_id: Mapped[int] = mapped_column(ForeignKey("ordering_platform.platform_id"), nullable=False)
    platform_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("platform_account.account_id"), nullable=True
    )
    variant_id: Mapped[int] = mapped_column(ForeignKey("product_variant.variant_id"), nullable=False)
    customer_type_id: Mapped[int | None] = mapped_column(ForeignKey("customer_type.customer_type_id"), nullable=True)
    billing_party_id: Mapped[int | None] = mapped_column(ForeignKey("billing_party.billing_party_id"), nullable=True)
    payment_method_id: Mapped[int | None] = mapped_column(
        ForeignKey("payment_method.payment_method_id"), nullable=True
    )
    card_id: Mapped[int | None] = mapped_column(ForeignKey("payment_card.card_id"), nullable=True)
    # Which Company/Bank this order's payment drew from - the debit side of the fund
    # ledger (see app/models/funds.py). Denormalized directly onto the order (like
    # pincode) rather than derived via card_id, since non-Card payment methods (RTGS,
    # ...) have no card to derive it from at all. For Card orders these are copied from
    # the resolved card at insert time; for COD they're left blank, since no company
    # funds move at order time.
    company_id: Mapped[int | None] = mapped_column(ForeignKey("company.company_id"), nullable=True)
    bank_id: Mapped[int | None] = mapped_column(ForeignKey("bank.bank_id"), nullable=True)
    order_status_id: Mapped[int] = mapped_column(ForeignKey("order_status.status_id"), nullable=False)
    # The Excel upload this order came from (NULL for orders entered by hand).
    import_batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("order_import_batch.batch_id", ondelete="SET NULL"), nullable=True, index=True
    )

    ordered_by: Mapped[int] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.user_id"), nullable=True)

    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    total_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    pincode: Mapped[str | None] = mapped_column(String(10), nullable=True)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    order_source: Mapped[str] = mapped_column(String(12), nullable=False, default="Manual")
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Courier tracking IDs / invoice numbers this order line was given, as free text
    # (space/comma-separated - an order for many units often carries many of each). Used
    # only to match a later flyer/tracking upload back to this order - see
    # app/services/excel_flyer_import.py. Not a foreign key: these are courier-assigned
    # strings, not master data.
    shipment_refs: Mapped[str | None] = mapped_column(Text, nullable=True)
    invoice_refs: Mapped[str | None] = mapped_column(Text, nullable=True)

    platform = relationship("OrderingPlatform")
    platform_account = relationship("PlatformAccount")
    variant = relationship("ProductVariant")
    customer_type = relationship("CustomerType")
    billing_party = relationship("BillingParty")
    payment_method = relationship("PaymentMethod")
    card = relationship("PaymentCard")
    company = relationship("Company")
    bank = relationship("Bank")
    order_status = relationship("OrderStatus")
