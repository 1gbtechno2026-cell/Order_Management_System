"""Full, read-only backup: every database table as CSV (via PostgreSQL COPY, exact values,
header row included) plus a copy of the spreadsheet/input files and uploads folder.

Nothing is modified or deleted. Card numbers stay Fernet-encrypted exactly as stored, so
keep CARD_ENCRYPTION_KEY (backend/.env) - without it the encrypted columns can't be read.

Usage (from backend/):  python -m scripts.backup_data [destination_dir]
"""

import shutil
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import inspect

from app import models  # noqa: F401
from app.database import engine

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent


def main() -> None:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "backups" / f"backup_{stamp}"
    (dest / "database").mkdir(parents=True, exist_ok=True)
    (dest / "input_files").mkdir(exist_ok=True)

    tables = sorted(inspect(engine).get_table_names())
    manifest = []
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        for table in tables:
            path = dest / "database" / f"{table}.csv"
            with cur.copy(f'COPY "{table}" TO STDOUT WITH (FORMAT CSV, HEADER)') as copy, open(path, "wb") as fh:
                for chunk in copy:
                    fh.write(bytes(chunk))
            cur.execute(f'SELECT COUNT(*) FROM "{table}"')
            manifest.append((table, cur.fetchone()[0], path.stat().st_size))
    finally:
        raw.close()

    copied = []
    for folder in (ROOT, BACKEND):
        for f in folder.glob("*.xlsx"):
            target = dest / "input_files" / folder.name / f.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
            copied.append(str(f.relative_to(ROOT)))
    uploads = BACKEND / "uploads"
    if uploads.exists() and any(uploads.iterdir()):
        shutil.copytree(uploads, dest / "uploads", dirs_exist_ok=True)

    with open(dest / "MANIFEST.txt", "w", encoding="utf-8") as fh:
        fh.write(f"Backup {stamp}\n\nTable rows bytes\n")
        fh.writelines(f"{t} {n} {b}\n" for t, n, b in manifest)
        fh.write("\nInput files copied:\n" + "\n".join(copied) + "\n")
    print(f"Backup written to {dest}")
    for t, n, _ in manifest:
        print(f"  {t}: {n} rows")
    print(f"  {len(copied)} spreadsheet files copied")


if __name__ == "__main__":
    main()
