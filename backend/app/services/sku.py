"""Generates a short code for a record so the Ordering team can write one value instead of
several free-text fields that all have to match exactly. Auto-filled on creation when left
blank; the field stays editable, so an admin can still set a custom code if they'd rather.

Model Code, Variant SKU, and Billing Code are all "smart" (semantic) codes built from the
record's own attributes - e.g. Motorola / "g37 power" -> "MOT-G37P" for a Model, the same
plus 128GB / Nautical Blue -> "MOT-G37P-128G-NBLU" for a Variant (see
app/services/code_generator.py for the abbreviation rules themselves, kept separate and
DB-agnostic there). Semantic codes CAN collide (two different records can reasonably
abbreviate the same way) - _make_unique below appends -2, -3, ... on collision so the DB's
UNIQUE constraint is never violated.
"""

from sqlalchemy.orm import Session

from app.models.lookups import BillingParty
from app.models.product import ProductModel, ProductVariant
from app.services.code_generator import CodeGenerator

_code_generator = CodeGenerator()


def _make_unique(db: Session, model, column_name: str, base_code: str) -> str:
    """Appends -2, -3, ... until the code doesn't collide with an existing one."""
    column = getattr(model, column_name)
    candidate = base_code
    suffix = 1
    while db.query(model).filter(column == candidate).first() is not None:
        suffix += 1
        candidate = f"{base_code}-{suffix}"
    return candidate


def generate_model_code(db: Session, brand: str | None, model_name: str | None) -> str:
    base = _code_generator.generate_model_code(brand, model_name)
    return _make_unique(db, ProductModel, "model_code", base)


def generate_variant_sku(
    db: Session, brand: str | None, model_name: str | None, variant_spec: str | None, color: str | None
) -> str:
    base = _code_generator.generate_product_sku(brand, model_name, variant_spec, color)
    return _make_unique(db, ProductVariant, "sku", base)


def generate_billing_code(db: Session, state: str | None, city: str | None, company_name: str | None) -> str:
    base = _code_generator.generate_billing_code(state, city, company_name)
    return _make_unique(db, BillingParty, "billing_code", base)
