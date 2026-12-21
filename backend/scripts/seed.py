"""Seeds the master data that was already confirmed in the schema manifest (the same
defaults pre-filled on the printable worksheets) plus a first Admin user so someone can log
in. Safe to re-run - every insert is get-or-create.

Usage (from backend/):  python -m scripts.seed
"""

from app.auth.security import hash_password
from app.config import settings
from app.database import SessionLocal
from app.models.lookups import CustomerType, OrderStatus, PaymentMethod
from app.models.platform import OrderingPlatform
from app.models.product import Brand
from app.models.user import User, UserRole

PLATFORMS = ["Flipkart", "Amazon", "OPPO", "Realme", "Swiggy", "JioMart"]
BRANDS = ["Apple", "Samsung", "Motorola", "Redmi", "OPPO", "Realme"]
CUSTOMER_TYPES = ["B2B", "B2C"]
PAYMENT_METHODS = ["COD", "Card", "RTGS", "Other"]
ORDER_STATUSES = [
    ("Placed", 1), ("Confirmed", 2), ("Delivered", 3), ("Cancelled", 4), ("Returned", 5),
    ("ONP", 6), ("Intransit", 7), ("Partially Delivered", 8), ("Refunded", 9),
]


def get_or_create(db, model, unique_field, value, **extra):
    existing = db.query(model).filter(getattr(model, unique_field) == value).first()
    if existing:
        return existing
    obj = model(**{unique_field: value}, **extra)
    db.add(obj)
    db.flush()
    return obj


def main():
    db = SessionLocal()
    try:
        for name in PLATFORMS:
            get_or_create(db, OrderingPlatform, "platform_name", name)
        for name in BRANDS:
            get_or_create(db, Brand, "brand_name", name)
        for name in CUSTOMER_TYPES:
            get_or_create(db, CustomerType, "customer_type", name)
        for name in PAYMENT_METHODS:
            get_or_create(db, PaymentMethod, "method_name", name)
        for name, order in ORDER_STATUSES:
            get_or_create(db, OrderStatus, "status_name", name, sort_order=order)

        if db.query(User).count() == 0:
            db.add(
                User(
                    name=settings.first_admin_name,
                    email=settings.first_admin_email,
                    password_hash=hash_password(settings.first_admin_password),
                    role=UserRole.ADMIN,
                )
            )
            print(f"Created first admin user: {settings.first_admin_email}")

        db.commit()
        print("Seed complete.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
