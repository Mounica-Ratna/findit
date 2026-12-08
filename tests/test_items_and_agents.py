"""Item reporting, upload validation, automatic Coordinator, and privacy tests."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_photo_upload_validation(client: TestClient) -> None:
    headers = {"Authorization": "Bearer token-student-a"}
    bad_type = client.post(
        "/api/items/analyze-photo",
        headers=headers,
        files={"photo": ("test.txt", b"hello", "text/plain")},
    )
    assert bad_type.status_code == 400

    valid = client.post(
        "/api/items/analyze-photo",
        headers=headers,
        files={"photo": ("bag.jpg", b"fake-jpeg-bytes", "image/jpeg")},
        data={"description": "Navy backpack"},
    )
    assert valid.status_code == 200
    body = valid.json()
    assert body["intake"]["category"] == "Bag"
    assert body["photo_url"].startswith("https://")


def test_private_details_never_exposed_in_any_api(client: TestClient) -> None:
    h_a = {"Authorization": "Bearer token-student-a"}
    h_b = {"Authorization": "Bearer token-student-b"}
    h_admin = {"Authorization": "Bearer token-admin"}

    secret_lost = "SECRET_LOST_CLUE_XYZ"
    secret_found = "SECRET_FOUND_CLUE_999"

    client.post(
        "/api/items/lost",
        headers=h_a,
        json={
            "category": "Bag",
            "description": "Navy backpack",
            "location_building": "Main Library",
            "occurred_at": "2026-12-07T14:00",
            "private_clues": secret_lost,
        },
    )
    res_found = client.post(
        "/api/items/found",
        headers=h_b,
        json={
            "category": "Bag",
            "description": "Navy backpack",
            "location_building": "Main Library",
            "occurred_at": "2026-12-07T16:00",
            "hidden_details": secret_found,
        },
    )
    assert res_found.status_code == 201
    assert res_found.json()["matches_created"] == 1

    for resp in [
        client.get("/api/home"),
        client.get("/api/items/mine", headers=h_a),
        client.get("/api/items/mine", headers=h_b),
        client.get("/api/matches", headers=h_a),
        client.get("/api/admin/dashboard", headers=h_admin),
    ]:
        text = resp.text
        assert secret_lost not in text
        assert secret_found not in text
