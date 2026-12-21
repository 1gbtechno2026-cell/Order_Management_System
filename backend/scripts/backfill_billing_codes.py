"""One-time fix for billing parties created before the auto-generate-a-Code feature
existed - those rows never got a chance to have one filled in. Safe to re-run; only
touches parties whose billing_code is still blank.

Usage (from backend/):  python -m scripts.backfill_billing_codes
"""

from app.database import SessionLocal
from app.models.lookups import BillingParty
from app.services.sku import generate_billing_code


def main():
    db = SessionLocal()
    try:
        blank = db.query(BillingParty).filter(
            (BillingParty.billing_code.is_(None)) | (BillingParty.billing_code == "")
        ).all()
        for party in blank:
            party.billing_code = generate_billing_code(db)
            print(f"  billing_party_id={party.billing_party_id} ({party.gst_name}): assigned code '{party.billing_code}'")
        db.commit()
        print(f"\nDone. Assigned a code to {len(blank)} billing part(y/ies).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
