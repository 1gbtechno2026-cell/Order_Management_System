"""One-time fix for variants created before the auto-generate-a-Code feature existed -
those rows never got a chance to have one filled in. Safe to re-run; only touches variants
whose sku is still blank.

Usage (from backend/):  python -m scripts.backfill_variant_skus
"""

from app.database import SessionLocal
from app.models.product import ProductVariant
from app.services.sku import generate_variant_sku


def main():
    db = SessionLocal()
    try:
        blank = db.query(ProductVariant).filter(
            (ProductVariant.sku.is_(None)) | (ProductVariant.sku == "")
        ).all()
        for variant in blank:
            variant.sku = generate_variant_sku(db)
            print(f"  variant_id={variant.variant_id}: assigned code '{variant.sku}'")
        db.commit()
        print(f"\nDone. Assigned a code to {len(blank)} variant(s).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
