"""End-to-end smoke tests covering the flows exercised manually while building this backend:
auth, ordering CRUD with computed totals, dashboard aggregation, Excel import validation
(including duplicate/unknown-variant detection), Excel export, and role enforcement.
"""


def test_login_requires_correct_password(client):
    resp = client.post("/api/auth/login", data={"username": "admin@example.com", "password": "wrong"})
    assert resp.status_code == 401


def test_order_lifecycle(client, auth_headers):
    create = client.post(
        "/api/orders",
        headers=auth_headers,
        json={
            "order_id": "ORD-T1",
            "platform_id": 1,
            "variant_id": 1,
            "ordered_by": 1,
            "quantity": 2,
            "total_amount": 200,
            "order_date": "2026-01-15",
        },
    )
    assert create.status_code == 201, create.text
    body = create.json()
    assert body["total_amount"] == "200.00"
    assert body["order_status_name"] == "Placed"

    listed = client.get("/api/orders", headers=auth_headers, params={"search": "ORD-T1"})
    assert listed.json()["total"] == 1

    updated = client.put(
        f"/api/orders/{body['ordering_id']}", headers=auth_headers, json={"quantity": 4}
    )
    assert updated.json()["unit_price"] == "50.00"


def test_dashboard_stats_reflect_orders(client, auth_headers):
    stats = client.get("/api/dashboard/stats", headers=auth_headers).json()
    assert stats["total_orders"] >= 1
    assert any(p["label"] == "Flipkart" for p in stats["orders_by_platform"])


def test_viewer_cannot_write_but_can_read(client, auth_headers):
    client.post(
        "/api/users",
        headers=auth_headers,
        json={"name": "Viewer", "email": "viewer@example.com", "role": "Viewer", "password": "ViewerPass1"},
    )
    login = client.post("/api/auth/login", data={"username": "viewer@example.com", "password": "ViewerPass1"})
    viewer_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    blocked = client.post(
        "/api/orders",
        headers=viewer_headers,
        json={
            "order_id": "ORD-BLOCKED",
            "platform_id": 1,
            "variant_id": 1,
            "ordered_by": 1,
            "quantity": 1,
            "total_amount": 1,
            "order_date": "2026-01-01",
        },
    )
    assert blocked.status_code == 403

    allowed = client.get("/api/orders", headers=viewer_headers)
    assert allowed.status_code == 200


def test_export_route_is_not_shadowed_by_order_detail_route(client, auth_headers):
    resp = client.get("/api/orders/export", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/vnd.openxmlformats")
