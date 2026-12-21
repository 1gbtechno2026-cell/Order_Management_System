from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class OrderImportBatch(Base):
    """One confirmed Excel upload of orders - the link back from an order to the file it came
    from, which is what lets a summary be produced for a single upload."""

    __tablename__ = "order_import_batch"

    batch_id: Mapped[int] = mapped_column(primary_key=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    order_source: Mapped[str] = mapped_column(String(12), nullable=False, default="Manual")
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.user_id"), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
