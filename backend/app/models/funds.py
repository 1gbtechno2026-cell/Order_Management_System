"""Treasury/fund tracking: your own business entities (Company), the banks they hold
accounts at (Bank), and the inward deposits that fund those accounts (InwardFund) - e.g.
"DASHMOBILE deposited 1,00,00,000 into ICICI via RTGS". Consumption against these deposits
is computed from ordering_data (see app/services/analytics.py::fund_balance_breakdown),
not stored here - a balance is always inward minus consumed, never a stored running total,
so it can never drift out of sync with the orders it's meant to reconcile against.

Bank and Company are small, deliberately-curated lists (like Platforms) - never
auto-created from an import, unlike GST parties/platform accounts/cards, because a typo
here would silently misallocate real money between reconciliation buckets.
"""

from datetime import date

from sqlalchemy import Boolean, Date, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin


class Company(Base):
    __tablename__ = "company"

    company_id: Mapped[int] = mapped_column(primary_key=True)
    company_name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    # A business can hold multiple GST registrations, even within one state, each under a
    # different company name - this is that entity's own GSTIN (a partial unique index in
    # the DB enforces "unique whenever given", not enforced at the ORM level so multiple
    # companies can still share a not-yet-recorded NULL).
    gst_no: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Bank(Base):
    __tablename__ = "bank"

    bank_id: Mapped[int] = mapped_column(primary_key=True)
    bank_name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    status: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class InwardFund(Base, TimestampMixin):
    """One deposit into a Company's account at a Bank via a given Payment Mode - the
    credit side of the balance. The debit side is orders whose (company_id, bank_id,
    payment_method_id) match, summed on the fly - see fund_balance_breakdown."""

    __tablename__ = "inward_fund"

    inward_id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("company.company_id"), nullable=False)
    bank_id: Mapped[int] = mapped_column(ForeignKey("bank.bank_id"), nullable=False)
    payment_method_id: Mapped[int] = mapped_column(ForeignKey("payment_method.payment_method_id"), nullable=False)
    # Which specific card/login this deposit topped up, e.g. "this RTGS deposit was for
    # ICICI Parent Card XYZ" - optional, since plenty of deposits are just "money into the
    # bank account" with no one card in mind. When given, its own Bank/Company are
    # authoritative over whatever this row's Bank/Company say - same rule Orders already
    # follows for a Card payment (see excel_import.py's confirm_order_import).
    card_id: Mapped[int | None] = mapped_column(ForeignKey("payment_card.card_id", ondelete="SET NULL"), nullable=True)
    amount: Mapped[float] = mapped_column(Numeric(16, 2), nullable=False)
    fund_date: Mapped[date] = mapped_column(Date, nullable=False)
    reference_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The manually-entered starting balance for a Company/Bank(/Card) that has no history yet
    # (onboarding this system, or a brand-new account) - stored as an ordinary deposit (so it
    # flows through the same balance math with no special-casing) and only flagged so the UI
    # can show it distinctly from a real day-to-day deposit. Every month after this one
    # doesn't need its own entry - "this month's opening" is just "last month's closing",
    # already true by construction since balance is never a stored running total - see
    # app/services/analytics.py::monthly_fund_statement.
    is_opening_balance: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.user_id"), nullable=False)

    company = relationship("Company")
    bank = relationship("Bank")
    payment_method = relationship("PaymentMethod")
    card = relationship("PaymentCard")
