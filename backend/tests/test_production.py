import pytest
from pydantic import ValidationError

from app.config import Settings

GOOD = dict(
    environment="production",
    database_url="postgresql+psycopg://u:p@db/app",
    jwt_secret_key="x" * 48,
    card_encryption_key="Zx3n8pQvL2mR7tYaB1cD4eF6gH9jK0lMnOpQrStUvWx=",
    first_admin_password="a-real-strong-password",
    allowed_origins="https://orders.example.com",
)


def make(**overrides):
    return Settings(_env_file=None, **{**GOOD, **overrides})


def test_valid_production_config_loads():
    assert make().is_production
    assert make().docs_enabled is False


@pytest.mark.parametrize(
    "override",
    [
        {"jwt_secret_key": "short"},
        {"jwt_secret_key": "change-this-" + "x" * 40},
        {"first_admin_password": "change-this-password"},
        {"allowed_origins": ""},
        {"allowed_origins": "*"},
        {"database_url": "sqlite:///x.db"},
    ],
)
def test_unsafe_production_config_is_rejected(override):
    with pytest.raises(ValidationError):
        make(**override)


def test_health_and_ready(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/ready").json() == {"status": "ready"}


def test_security_headers_and_request_id(client):
    resp = client.get("/api/health", headers={"X-Request-ID": "abc123"})
    assert resp.headers["x-request-id"] == "abc123"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"


def test_login_rate_limit(client):
    for _ in range(5):
        assert client.post("/api/auth/login", data={"username": "nobody@example.com", "password": "x"}).status_code == 401
    blocked = client.post("/api/auth/login", data={"username": "nobody@example.com", "password": "x"})
    assert blocked.status_code == 429
    assert "retry-after" in blocked.headers


def test_order_update_rejects_zero_quantity(client, auth_headers):
    created = client.post(
        "/api/orders",
        headers=auth_headers,
        json={"order_id": "ORD-Z1", "platform_id": 1, "variant_id": 1, "ordered_by": 1,
              "quantity": 1, "total_amount": 10, "order_date": "2026-01-15"},
    ).json()
    resp = client.put(f"/api/orders/{created['ordering_id']}", headers=auth_headers, json={"quantity": 0})
    assert resp.status_code == 422


def test_unauthenticated_requests_are_rejected(client):
    assert client.get("/api/orders").status_code == 401


def test_dashboard_single_pass_totals_match_expected(client, auth_headers):
    def order(oid, qty, amount, customer_type_id, status_id):
        r = client.post(
            "/api/orders",
            headers=auth_headers,
            json={"order_id": oid, "platform_id": 1, "variant_id": 1, "ordered_by": 1, "quantity": qty,
                  "total_amount": amount, "customer_type_id": customer_type_id,
                  "order_status_id": status_id, "order_date": "2030-05-01"},
        )
        assert r.status_code == 201, r.text

    # Isolated date window (2030-05) so other tests' orders don't interfere.
    order("DASH-1", 2, 200, 1, 2)  # B2B, Delivered
    order("DASH-2", 3, 90, 2, 1)   # B2C, Placed
    order("DASH-3", 1, 50, None, 2)  # no customer type, Delivered
    stats = client.get(
        "/api/dashboard/stats", headers=auth_headers, params={"date_from": "2030-05-01", "date_to": "2030-05-31"}
    ).json()
    assert stats["total_orders"] == 3
    assert stats["total_quantity"] == 6
    assert float(stats["total_order_value"]) == 340
    assert stats["total_delivered_quantity"] == 3
    assert (stats["b2b_quantity"], float(stats["b2b_amount"]), stats["b2b_delivered_quantity"]) == (2, 200, 2)
    assert (stats["b2c_quantity"], float(stats["b2c_amount"]), stats["b2c_delivered_quantity"]) == (3, 90, 0)
    assert stats["manual_quantity"] == 6 and stats["automation_quantity"] == 0
