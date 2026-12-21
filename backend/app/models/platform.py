from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin


class OrderingPlatform(Base, TimestampMixin):
    __tablename__ = "ordering_platform"

    platform_id: Mapped[int] = mapped_column(primary_key=True)
    platform_name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    status: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    accounts: Mapped[list["PlatformAccount"]] = relationship(back_populates="platform")


class PlatformAccount(Base, TimestampMixin):
    __tablename__ = "platform_account"
    __table_args__ = (UniqueConstraint("platform_id", "account_identifier", name="uq_platform_account_identifier"),)

    account_id: Mapped[int] = mapped_column(primary_key=True)
    platform_id: Mapped[int] = mapped_column(ForeignKey("ordering_platform.platform_id"), nullable=False)
    account_identifier: Mapped[str] = mapped_column(String(150), nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    parent_email: Mapped[str | None] = mapped_column(String(150), nullable=True)
    label: Mapped[str | None] = mapped_column(String(150), nullable=True)
    status: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    platform: Mapped["OrderingPlatform"] = relationship(back_populates="accounts")
