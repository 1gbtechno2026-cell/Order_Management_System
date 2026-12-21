"""One-time fix for payment_card rows created before resolve_or_create_card learned to
detect card numbers: any row whose card_label is itself a bare card number (created by an
early version of the order-import auto-create, before it routed numbers through
encryption) gets that number encrypted properly and the plaintext label replaced with a
masked one. Safe to re-run - only touches rows that still look unencrypted.

Usage (from backend/):  python -m scripts.encrypt_legacy_card_labels
"""

from app.database import SessionLocal
from app.models.payment_card import PaymentCard
from app.services.encryption import encrypt_card_number, fingerprint_card_number
from app.services.lookup_resolver import _looks_like_card_number


def main():
    db = SessionLocal()
    try:
        candidates = (
            db.query(PaymentCard)
            .filter(PaymentCard.card_number_enc.is_(None), PaymentCard.card_label.isnot(None))
            .all()
        )
        fixed = 0
        for card in candidates:
            label = card.card_label.strip()
            if not _looks_like_card_number(label):
                continue
            digits = label.replace(" ", "").replace("-", "")
            last4 = digits[-4:]
            card.card_number_enc = encrypt_card_number(digits)
            card.card_fingerprint = fingerprint_card_number(digits)
            card.card_last4 = last4
            card.card_label = f"Card •••• {last4}"
            fixed += 1
            print(f"  card_id={card.card_id}: encrypted, label -> 'Card •••• {last4}'")
        db.commit()
        print(f"\nDone. Re-encrypted {fixed} of {len(candidates)} checked row(s).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
