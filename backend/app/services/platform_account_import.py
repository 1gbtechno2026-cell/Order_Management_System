"""Bulk import for Platform Accounts - same validate/preview/confirm shape as the orders
import, for operations that run under thousands of platform logins (e.g. seller accounts
created per order for volume/limit reasons) where adding them one at a time through the
Add button isn't realistic.
"""

import re
import time
import uuid
from dataclasses import dataclass, field
from io import BytesIO

import pandas as pd
from sqlalchemy.orm import Session

from app.models.platform import OrderingPlatform, PlatformAccount

COLUMN_ALIASES = {
    "platform": "platform",
    "accountidlogin": "account_identifier",
    "accountid": "account_identifier",
    "platformid": "account_identifier",
    "login": "account_identifier",
    "phoneno": "phone_number",
    "phone": "phone_number",
    "phonenumber": "phone_number",
    "parentemailid": "parent_email",
    "parentemail": "parent_email",
    "email": "parent_email",
    "label": "label",
    "notes": "label",
}


def _normalize_header(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h).strip().lower())


def _clean_str(v) -> str | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip()
    return s or None


@dataclass
class PendingAccountImport:
    rows: list[dict]
    created_at: float = field(default_factory=time.time)


_PENDING: dict[str, PendingAccountImport] = {}
PENDING_TTL_SECONDS = 3600


def _prune_pending():
    cutoff = time.time() - PENDING_TTL_SECONDS
    for token in [t for t, p in _PENDING.items() if p.created_at < cutoff]:
        del _PENDING[token]


def preview_platform_account_import(db: Session, file_bytes: bytes) -> dict:
    _prune_pending()
    df = pd.read_excel(BytesIO(file_bytes), dtype=object)
    df.columns = [COLUMN_ALIASES.get(_normalize_header(c), _normalize_header(c)) for c in df.columns]
    rows = df.to_dict(orient="records")

    platforms_by_name = {p.platform_name.lower(): p.platform_id for p in db.query(OrderingPlatform).all()}
    existing_pairs = {
        (platform_id, identifier.lower())
        for platform_id, identifier in db.query(PlatformAccount.platform_id, PlatformAccount.account_identifier).all()
    }
    seen_pairs: set[tuple[int, str]] = set()

    valid: list[dict] = []
    errors: list[dict] = []
    duplicates: list[dict] = []

    for i, row in enumerate(rows, start=2):
        platform_name = _clean_str(row.get("platform"))
        account_identifier = _clean_str(row.get("account_identifier"))
        row_errors = []

        platform_id = None
        if not platform_name:
            row_errors.append("Platform is missing")
        else:
            platform_id = platforms_by_name.get(platform_name.lower())
            if platform_id is None:
                row_errors.append(f"Unknown platform '{platform_name}' - add it under Master Data > Platforms first")

        if not account_identifier:
            row_errors.append("Account ID / Login is missing")

        if row_errors:
            errors.append({"row_number": i, "errors": row_errors, "data": row})
            continue

        pair = (platform_id, account_identifier.lower())
        if pair in existing_pairs or pair in seen_pairs:
            duplicates.append({"row_number": i, "errors": ["This platform + account already exists"], "data": row})
            continue
        seen_pairs.add(pair)

        valid.append(
            {
                "platform_id": platform_id,
                "account_identifier": account_identifier,
                "phone_number": _clean_str(row.get("phone_number")),
                "parent_email": _clean_str(row.get("parent_email")),
                "label": _clean_str(row.get("label")),
            }
        )

    token = str(uuid.uuid4())
    _PENDING[token] = PendingAccountImport(rows=valid)

    return {
        "import_token": token,
        "total_rows": len(rows),
        "valid_rows": len(valid),
        "error_rows": len(errors),
        "duplicate_rows": len(duplicates),
        "errors": errors,
        "duplicates": duplicates,
    }


def confirm_platform_account_import(db: Session, import_token: str) -> dict:
    pending = _PENDING.get(import_token)
    if pending is None:
        raise ValueError("This import has expired or was already confirmed - please re-upload and preview again")

    for row in pending.rows:
        db.add(PlatformAccount(**row))
    db.commit()
    inserted = len(pending.rows)
    del _PENDING[import_token]
    return {"inserted": inserted, "skipped": 0}
