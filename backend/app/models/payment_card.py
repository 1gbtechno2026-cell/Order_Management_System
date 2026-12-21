from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, utcnow


class PaymentCard(Base, TimestampMixin):
    __tablename__ = "payment_card"

    card_id: Mapped[int] = mapped_column(primary_key=True)
    card_label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cardholder_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    # The issuing bank - set once (usually on the Parent Card); a Child Card inherits its
    # parent's bank automatically if not given its own, since a virtual card is issued by
    # the same bank as the physical card it's spawned from. FK (not free text) since this
    # feeds fund-balance reconciliation (see app/models/funds.py) where a typo would
    # silently misallocate spend to the wrong bank bucket.
    bank_id: Mapped[int | None] = mapped_column(ForeignKey("bank.bank_id"), nullable=True)
    # Which of your own business entities this card belongs to - same inheritance rule as
    # bank_id, and same reason it's an FK.
    company_id: Mapped[int | None] = mapped_column(ForeignKey("company.company_id"), nullable=True)
    # The last 5 digits (not 4) - with a bank sometimes holding 1,000+ virtual child cards,
    # 4 digits (10,000 possibilities) collides between two real, different cards often enough
    # to matter; 5 (100,000) is the one identification format used everywhere a card needs a
    # human-readable identity, whether it was entered as a full number, a pre-masked string
    # (e.g. "55XXXXXXXX09625"), or has no real number at all - see
    # app/services/lookup_resolver.py::resolve_or_create_card.
    card_last5: Mapped[str | None] = mapped_column(String(5), nullable=True)
    # Full PAN, encrypted at rest (Fernet, key in .env - see app/services/encryption.py).
    # Never returned by the API except through the audited reveal endpoint.
    card_number_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # Deterministic HMAC of the PAN, used only to detect "already imported this card
    # number" without ever storing or comparing plaintext for that purpose - Fernet
    # ciphertext isn't comparable across encryptions of the same value.
    card_fingerprint: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    parent_card_id: Mapped[int | None] = mapped_column(ForeignKey("payment_card.card_id"), nullable=True)
    # Whether this card's balance is pooled with every other floater card at the SAME Bank
    # (same idea ICICI already got as a hardcoded whole-bank rule - see the old POOLED_BANKS
    # constant in analytics.py) - now a per-card choice instead, since a bank can hold a mix
    # of cards that share one fungible pool and cards that are each their own separate
    # balance. Only meaningful on a Parent Card - see app/services/analytics.py::_fund_cells,
    # which always resolves pooling from the EFFECTIVE PARENT, so a Child Card's own value
    # here is never actually read.
    is_floater: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    parent_card: Mapped["PaymentCard | None"] = relationship(remote_side=[card_id])
    bank = relationship("Bank")
    company = relationship("Company")

    @property
    def parent_card_label(self) -> str | None:
        return self.parent_card.card_label if self.parent_card else None

    @property
    def has_full_number(self) -> bool:
        """Whether a real number was ever given for this card (so /reveal has something to
        decrypt) - NOT the same question as "does it have a card_last5", since that's also
        set for a card identified only by a partially-masked entry (e.g.
        "55XXXXXXXX096025") with no real number behind it at all."""
        return self.card_number_enc is not None

    @property
    def bank_name(self) -> str | None:
        return self.bank.bank_name if self.bank else None

    @property
    def company_name(self) -> str | None:
        return self.company.company_name if self.company else None


class CardAccessLog(Base):
    __tablename__ = "card_access_log"

    log_id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("payment_card.card_id"), nullable=False)
    accessed_by: Mapped[int] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    accessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
