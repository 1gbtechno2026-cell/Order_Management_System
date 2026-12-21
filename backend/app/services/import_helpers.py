"""Cell-cleaning helpers shared by every Excel import (orders, fund entries, ...)."""

import re
from datetime import date, datetime

import pandas as pd


def clean_str(v) -> str | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip()
    return s or None


def dedupe_refs(v) -> str | None:
    """For a Shipment IDs/Invoice Nos cell: space/comma-separated tokens, deduplicated while
    keeping first-seen order. A real shipment's Invoice No is often the SAME for every unit
    in that batch (see excel_flyer_import.py's module docstring - one invoice can cover many
    physical units, each with its OWN Tracking ID) - a source file listing that one invoice
    once per unit (e.g. 20 times for a 20-piece shipment) is real data, not 20 different
    invoices, and storing it verbatim would just repeat the same token pointlessly."""
    cleaned = clean_str(v)
    if cleaned is None:
        return None
    tokens = [t for t in re.split(r"[\s,]+", cleaned) if t]
    seen: set[str] = set()
    deduped = []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            deduped.append(t)
    return " ".join(deduped) if deduped else None


# The three columns an order/status upload gives instead of a single free-text Status -
# every line always states its exact outcome as a quantity split, never just a label.
SPLIT_STATUS_NAMES = {"delivered_qty": "Delivered", "cancel_qty": "Cancelled", "int_qty": "Intransit"}


def parse_nonneg_int(value) -> int | None:
    """None/blank -> 0 (column just wasn't given for this row). A genuinely bad value
    (negative, not a whole number) returns None so the caller can report it."""
    if value is None or (isinstance(value, float) and pd.isna(value)) or str(value).strip() == "":
        return 0
    try:
        n = int(float(value))
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


_ISO_DATE_RE = re.compile(r"^\d{4}-\d{1,2}-\d{1,2}$")


def parse_date(v) -> date | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    text = str(v).strip()
    # Unambiguous YYYY-MM-DD first: pandas' dayfirst flag (needed below for the common
    # Indian DD/MM/YYYY typed dates) otherwise mis-parses ISO strings too, e.g. treating
    # "2026-09-03" as 9 March instead of 3 September.
    if _ISO_DATE_RE.match(text):
        parsed = pd.to_datetime(text, errors="coerce", dayfirst=False)
    else:
        parsed = pd.to_datetime(text, errors="coerce", dayfirst=True)
    if pd.isna(parsed):
        return None
    return parsed.date()
