from fastapi import HTTPException, UploadFile, status

# 20 MB - generous for a legitimate orders/flyer/card spreadsheet (even a 50k-row file
# is a few MB), but enough to stop a huge or zip-bomb-style upload from being read fully
# into memory and handed to pandas/openpyxl uncapped.
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


async def read_upload_within_limit(file: UploadFile, max_bytes: int = MAX_UPLOAD_BYTES) -> bytes:
    """Reads an UploadFile in chunks, bailing out as soon as `max_bytes` is exceeded
    rather than buffering the whole thing first - a client-supplied Content-Length
    header can't be trusted, so the only reliable cap is checking as bytes actually
    arrive."""
    chunks = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File is too large - the limit is {max_bytes // (1024 * 1024)} MB",
            )
        chunks.append(chunk)
    return b"".join(chunks)
