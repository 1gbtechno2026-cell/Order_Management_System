import re

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.auth.roles import can_export, can_read
from app.database import get_db
from app.services.excel_export import export_model_drilldown_to_excel, export_monthly_summary_to_excel
from app.services.reports import get_upload, list_months_with_orders, list_recent_uploads, monthly_summary

router = APIRouter(prefix="/api/reports", tags=["reports"])

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/monthly-summary/months")
def get_summary_months(db: Session = Depends(get_db), _user=Depends(can_read)):
    """Months that actually have orders, newest first - what the month picker offers."""
    return list_months_with_orders(db)


@router.get("/uploads")
def get_recent_uploads(limit: int = 30, db: Session = Depends(get_db), _user=Depends(can_read)):
    """Recent confirmed order uploads, newest first - what the "Upload file" picker offers."""
    return list_recent_uploads(db, min(max(limit, 1), 100))


@router.get("/monthly-summary")
def get_monthly_summary(
    month: str | None = None,
    batch_id: int | None = None,
    platform_id: int | None = None,
    pincode: str | None = None,
    model_id: int | None = None,
    card_id: int | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_read),
):
    """`month` is YYYY-MM (omit for every month); `batch_id` limits it to one uploaded file;
    `platform_id`/`pincode`/`model_id`/`card_id` narrow it further, combinable with each
    other and with `month`/`batch_id`."""
    try:
        return monthly_summary(db, month, batch_id, platform_id, pincode, model_id, card_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/monthly-summary/export")
def export_monthly_summary(
    month: str | None = None,
    batch_id: int | None = None,
    platform_id: int | None = None,
    pincode: str | None = None,
    model_id: int | None = None,
    card_id: int | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_export),
):
    try:
        if batch_id is not None:
            upload = get_upload(db, batch_id)
            stem = re.sub(r"[^A-Za-z0-9_-]+", "_", upload.file_name.rsplit(".", 1)[0]).strip("_") or "upload"
            name = f"summary_{stem}" + (f"_{month}" if month else "")
        else:
            name = f"monthly_summary_{month or 'all_months'}"
        content = export_monthly_summary_to_excel(db, month, batch_id, platform_id, pincode, model_id, card_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename={name}.xlsx"},
    )


@router.get("/monthly-summary/model-drilldown/export")
def export_model_drilldown(
    month: str | None = None,
    batch_id: int | None = None,
    platform_id: int | None = None,
    pincode: str | None = None,
    model_id: int | None = None,
    card_id: int | None = None,
    db: Session = Depends(get_db),
    _user=Depends(can_export),
):
    """Platform > B2B/B2C > Model drill-down, flattened to one row per model - same filters
    as the main Monthly Summary export."""
    try:
        content = export_model_drilldown_to_excel(db, month, batch_id, platform_id, pincode, model_id, card_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename=platform_b2b_b2c_model_{month or 'all_months'}.xlsx"},
    )
