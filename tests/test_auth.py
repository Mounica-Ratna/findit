"""Authentication, authorization (401/403), and cross-user isolation tests."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_missing_token_returns_401(client: TestClient) -> None:
    for path in ["/api/profile", "/api/matches", "/api/notifications", "/api/admin/dashboard"]:
        res = client.get(path)
        assert res.status_code == 401


def test_invalid_token_returns_401(client: TestClient) -> None:
    res = client.get("/api/profile", headers={"Authorization": "Bearer bad-token"})
    assert res.status_code == 401


def test_non_admin_gets_403_on_admin_routes(client: TestClient) -> None:
    headers = {"Authorization": "Bearer token-student-a"}
    assert client.get("/api/admin/dashboard", headers=headers).status_code == 403
    assert client.patch("/api/admin/reports/x", headers=headers, json={"status": "collected"}).status_code == 403
    assert client.post("/api/matches/run/x", headers=headers).status_code == 403


def test_admin_can_access_admin_dashboard(client: TestClient) -> None:
    res = client.get("/api/admin/dashboard", headers={"Authorization": "Bearer token-admin"})
    assert res.status_code == 200
    assert "reports" in res.json()


def test_cross_user_access_blocked_with_403(client: TestClient) -> None:
    # Student A creates lost item, Student B creates matching found item
    h_a = {"Authorization": "Bearer token-student-a"}
    h_b = {"Authorization": "Bearer token-student-b"}

    client.post(
        "/api/items/lost",
        headers=h_a,
        json={
            "category": "Bag",
            "description": "Navy backpack",
            "location_building": "Main Library",
            "occurred_at": "2026-12-07T14:00",
            "private_clues": "CS-204 note",
        },
    )
    client.post(
        "/api/items/found",
        headers=h_b,
        json={
            "category": "Bag",
            "description": "Navy backpack",
            "location_building": "Main Library",
            "occurred_at": "2026-12-07T16:00",
            "hidden_details": "CS-204 sticky note and silver carabiner",
        },
    )

    matches = client.get("/api/matches", headers=h_a).json()["matches"]
    assert len(matches) == 1
    match_id = matches[0]["id"]

    # Student B cannot verify Student A's lost claim
    res = client.get(f"/api/verify/{match_id}", headers=h_b)
    assert res.status_code == 403
