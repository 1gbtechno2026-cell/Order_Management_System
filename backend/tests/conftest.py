import os

os.environ["ENVIRONMENT"] = "test"
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret")
os.environ.setdefault("CARD_ENCRYPTION_KEY", "Zx3n8pQvL2mR7tYaB1cD4eF6gH9jK0lMnOpQrStUvWx=")
os.environ.setdefault("FIRST_ADMIN_EMAIL", "admin@example.com")
os.environ.setdefault("FIRST_ADMIN_PASSWORD", "TestPass123")

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from app import models  # noqa: F401 registers all tables on Base.metadata
from app.auth.security import hash_password
from app.database import Base, get_db
from app.main import app
from app.models.lookups import CustomerType, OrderStatus, PaymentMethod
from app.models.platform import OrderingPlatform
from app.models.product import Brand, ProductModel, ProductVariant
from app.models.user import User, UserRole

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)


@event.listens_for(engine, "connect")
def _register_postgres_functions(dbapi_connection, _record):
    """Production runs on PostgreSQL; the dashboard uses its LEAST(), which SQLite lacks
    (SQLite's scalar min() is the equivalent)."""
    dbapi_connection.create_function("least", -1, lambda *a: min(x for x in a if x is not None) if any(x is not None for x in a) else None)


TestSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def _override_get_db():
    db = TestSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = _override_get_db


@pytest.fixture(scope="session", autouse=True)
def _seed_database():
    Base.metadata.create_all(bind=engine)
    db = TestSessionLocal()
    try:
        db.add(User(name="Admin", email="admin@example.com", password_hash=hash_password("TestPass123"), role=UserRole.ADMIN))
        db.add(OrderingPlatform(platform_name="Flipkart"))
        db.add(CustomerType(customer_type="B2B"))
        db.add(CustomerType(customer_type="B2C"))
        db.add(PaymentMethod(method_name="COD"))
        db.add(OrderStatus(status_name="Placed", sort_order=1))
        db.add(OrderStatus(status_name="Delivered", sort_order=2))
        db.add(Brand(brand_name="Apple"))
        db.flush()
        model = ProductModel(brand_id=1, model_name="iPhone 15")
        db.add(model)
        db.flush()
        db.add(ProductVariant(model_id=model.model_id, variant_spec="128GB", color="Black"))
        db.commit()
    finally:
        db.close()
    yield


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    from app.auth.rate_limit import reset_rate_limits

    reset_rate_limits()
    yield


@pytest.fixture()
def client():
    return TestClient(app)


@pytest.fixture()
def auth_headers(client):
    response = client.post("/api/auth/login", data={"username": "admin@example.com", "password": "TestPass123"})
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
