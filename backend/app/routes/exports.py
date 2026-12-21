from datetime import date

from fastapi import APIRouter, Depends, Response

from app.auth.roles import can_export
from app.database import get_db
from app.services.excel_export import export_all_master_data_to_excel, export_orders_to_excel
from app.services.orders import OrderFilters
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/orders/export", tags=["export"])
master_data_export_router = APIRouter(prefix="/api/master-data", tags=["export"])


@master_data_export_router.get("/export")
def export_master_data(db: Session = Depends(get_db), _user=Depends(can_export)):
    """Every Master Data table (Platforms, Brands, Models, Variants, Billing Parties,
    Payment Cards, ...) as one workbook, one sheet each - see
    excel_export.py::export_all_master_data_to_excel."""
    content = export_all_master_data_to_excel(db)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=master_data_export.xlsx"},
    )


@router.get("")
def export_orders(
    date_from: date | None = None,
    date_to: date | None = None,
    platform_id: int | None = None,
    customer_type_id: int | None = None,
    brand_id: int | None = None,
    model_id: int | None = None,
    variant_id: int | None = None,
    order_status_id: int | None = None,
    order_source: str | None = None,
    card_id: int | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_export),
):
    filters = OrderFilters(
        date_from=date_from,
        date_to=date_to,
        platform_id=platform_id,
        customer_type_id=customer_type_id,
        brand_id=brand_id,
        model_id=model_id,
        variant_id=variant_id,
        order_status_id=order_status_id,
        order_source=order_source,
        card_id=card_id,
        search=search,
    )
    content = export_orders_to_excel(db, filters)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=orders_export.xlsx"},
    )
