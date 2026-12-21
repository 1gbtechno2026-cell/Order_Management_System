from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin


class Brand(Base, TimestampMixin):
    __tablename__ = "brand"

    brand_id: Mapped[int] = mapped_column(primary_key=True)
    brand_name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    status: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    models: Mapped[list["ProductModel"]] = relationship(back_populates="brand")


class ProductModel(Base, TimestampMixin):
    __tablename__ = "product_model"
    __table_args__ = (UniqueConstraint("brand_id", "model_name", name="uq_model_brand_name"),)

    model_id: Mapped[int] = mapped_column(primary_key=True)
    brand_id: Mapped[int] = mapped_column(ForeignKey("brand.brand_id"), nullable=False)
    model_name: Mapped[str] = mapped_column(String(150), nullable=False)
    model_code: Mapped[str | None] = mapped_column(String(50), unique=True, nullable=True)
    os: Mapped[str | None] = mapped_column(String(50), nullable=True)
    product_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    status: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    brand: Mapped["Brand"] = relationship(back_populates="models")
    variants: Mapped[list["ProductVariant"]] = relationship(back_populates="model")


class ProductVariant(Base, TimestampMixin):
    __tablename__ = "product_variant"
    __table_args__ = (
        UniqueConstraint("model_id", "variant_spec", "color", name="uq_variant_model_spec_color"),
    )

    variant_id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("product_model.model_id"), nullable=False)
    variant_spec: Mapped[str] = mapped_column(String(100), nullable=False)
    color: Mapped[str] = mapped_column(String(50), nullable=False)
    sku: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    status: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    model: Mapped["ProductModel"] = relationship(back_populates="variants")
