from pydantic import BaseModel


class RowError(BaseModel):
    row_number: int
    errors: list[str]
    data: dict


class ImportPreview(BaseModel):
    import_token: str
    # Always equals valid_rows + error_rows + duplicate_rows - see file_row_count for how
    # many rows the uploaded Excel file itself has, which can be fewer (a multi-product row
    # splits into more than one of these - see _expand_multi_code_rows).
    total_rows: int
    file_row_count: int
    valid_rows: int
    error_rows: int
    duplicate_rows: int
    errors: list[RowError]
    duplicates: list[RowError]


class ImportConfirmResult(BaseModel):
    inserted: int
    skipped: int
    months: list[str] = []
    batch_id: int | None = None
    file_name: str | None = None
    warnings: list[str] = []


class StatusImportPreview(BaseModel):
    import_token: str
    total_rows: int
    matched_rows: int
    unmatched_rows: int
    unmatched: list[RowError]


class StatusImportConfirmResult(BaseModel):
    updated: int
    split_orders: int = 0


class FundImportPreview(BaseModel):
    import_token: str
    total_rows: int
    valid_rows: int
    error_rows: int
    errors: list[RowError]


class FundImportConfirmResult(BaseModel):
    inserted: int


class FlyerSkippedRow(BaseModel):
    row_number: int
    status: str


class FlyerUnmatchedRow(BaseModel):
    row_number: int
    tracking_id: str | None
    invoice_no: str | None
    status: str


class FlyerConflictRow(BaseModel):
    row_number: int
    tracking_id: str | None
    invoice_no: str | None
    matched_orders: list[str]
    note: str | None = None


class FlyerImportPreview(BaseModel):
    import_token: str
    total_rows: int
    delivered_rows: int
    applied_rows: int
    # The real unit total - can exceed applied_rows whenever a matched row's own Product
    # Quantity is more than 1 (one Tracking ID/Invoice No covering several units at once).
    new_unit_quantity: int
    already_recorded_rows: int
    skipped_rows: int
    unmatched_rows: int
    conflict_rows: int
    orders_now_delivered: int
    orders_now_partial: int
    skipped: list[FlyerSkippedRow]
    unmatched: list[FlyerUnmatchedRow]
    conflicts: list[FlyerConflictRow]


class FlyerImportConfirmResult(BaseModel):
    updated: int
    units_recorded: int
