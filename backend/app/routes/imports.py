from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from sqlalchemy.orm import Session

from app.auth.roles import can_import
from app.database import get_db
from app.models.user import User
from app.schemas.imports import (
    FlyerImportConfirmResult,
    FlyerImportPreview,
    ImportConfirmResult,
    ImportPreview,
    StatusImportConfirmResult,
    StatusImportPreview,
)
from app.services.excel_flyer_import import confirm_flyer_import, preview_flyer_import
from app.services.excel_import import confirm_order_import, preview_order_import
from app.services.excel_status_import import confirm_status_import, preview_status_import
from app.services.excel_templates import build_flyer_import_template, build_order_import_template, build_status_import_template
from app.utils.uploads import read_upload_within_limit

router = APIRouter(prefix="/api/orders/import", tags=["import"])

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/template")
def download_order_import_template(db: Session = Depends(get_db), _user=Depends(can_import)):
    return Response(
        content=build_order_import_template(db),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": "attachment; filename=orders_import_template.xlsx"},
    )


@router.post("/preview", response_model=ImportPreview)
async def preview_orders(
    file: UploadFile = File(...),
    default_platform_id: int | None = Form(None),
    default_ordered_by: int | None = Form(None),
    default_company_id: int | None = Form(None),
    order_source: str = Form("Manual"),
    db: Session = Depends(get_db),
    _user=Depends(can_import),
):
    if order_source not in ("Manual", "Automation"):
        raise HTTPException(status_code=400, detail="order_source must be 'Manual' or 'Automation'")
    content = await read_upload_within_limit(file)
    try:
        result = preview_order_import(
            db, content, default_platform_id, default_ordered_by, default_company_id, order_source, file.filename
        )
    except Exception as exc:  # malformed file, unreadable sheet, etc.
        raise HTTPException(status_code=400, detail=f"Could not read this file: {exc}") from exc
    return ImportPreview(**result)


@router.post("/confirm", response_model=ImportConfirmResult)
def confirm_orders(
    import_token: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(can_import),
):
    try:
        result = confirm_order_import(db, import_token, current_user.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ImportConfirmResult(**result)


status_router = APIRouter(prefix="/api/orders/status-import", tags=["import"])


@status_router.get("/template")
def download_status_import_template(_user=Depends(can_import)):
    return Response(
        content=build_status_import_template(),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": "attachment; filename=status_update_template.xlsx"},
    )


@status_router.post("/preview", response_model=StatusImportPreview)
async def preview_status(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _user=Depends(can_import),
):
    content = await read_upload_within_limit(file)
    try:
        result = preview_status_import(db, content)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read this file: {exc}") from exc
    return StatusImportPreview(**result)


@status_router.post("/confirm", response_model=StatusImportConfirmResult)
def confirm_status(
    import_token: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(can_import),
):
    try:
        result = confirm_status_import(db, import_token, current_user.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return StatusImportConfirmResult(**result)


# The post-order tracking ("flyer") upload - see app/services/excel_flyer_import.py for why
# it only ever acts on rows that mean "delivered".
flyer_router = APIRouter(prefix="/api/orders/flyer-import", tags=["import"])


@flyer_router.get("/template")
def download_flyer_import_template(_user=Depends(can_import)):
    return Response(
        content=build_flyer_import_template(),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": "attachment; filename=flyer_tracking_template.xlsx"},
    )


@flyer_router.post("/preview", response_model=FlyerImportPreview)
async def preview_flyer(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _user=Depends(can_import),
):
    content = await read_upload_within_limit(file)
    try:
        result = preview_flyer_import(db, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read this file: {exc}") from exc
    return FlyerImportPreview(**result)


@flyer_router.post("/confirm", response_model=FlyerImportConfirmResult)
def confirm_flyer(
    import_token: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(can_import),
):
    try:
        result = confirm_flyer_import(db, import_token, current_user.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FlyerImportConfirmResult(**result)
