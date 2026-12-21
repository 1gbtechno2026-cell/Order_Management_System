from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, Form
from sqlalchemy.orm import Session

from app.auth.roles import can_import_payment_cards
from app.database import get_db
from app.schemas.imports import ImportConfirmResult, ImportPreview
from app.services.excel_templates import build_payment_card_import_template
from app.services.payment_card_import import confirm_payment_card_import, preview_payment_card_import
from app.utils.uploads import read_upload_within_limit

router = APIRouter(prefix="/api/payment-cards/import", tags=["import"])

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/template")
def download_template(db: Session = Depends(get_db), _user=Depends(can_import_payment_cards)):
    return Response(
        content=build_payment_card_import_template(db),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": "attachment; filename=payment_cards_import_template.xlsx"},
    )


@router.post("/preview", response_model=ImportPreview)
async def preview(file: UploadFile = File(...), db: Session = Depends(get_db), _user=Depends(can_import_payment_cards)):
    content = await read_upload_within_limit(file)
    try:
        result = preview_payment_card_import(db, content)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read this file: {exc}") from exc
    return ImportPreview(**result)


@router.post("/confirm", response_model=ImportConfirmResult)
def confirm(import_token: str = Form(...), db: Session = Depends(get_db), _user=Depends(can_import_payment_cards)):
    try:
        result = confirm_payment_card_import(db, import_token)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ImportConfirmResult(**result)
