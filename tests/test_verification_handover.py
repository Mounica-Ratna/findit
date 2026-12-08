"""VerificationAgent (3 questions, max 3 attempts) and Handover scheduling tests."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _setup_match(client: TestClient) -> tuple[str, dict[str, str]]:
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
            "private_clues": "CS-204 sticky note",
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
    match_id = client.get("/api/matches", headers=h_a).json()["matches"][0]["id"]
    return match_id, h_a


def test_verification_max_attempts_and_handover(client: TestClient) -> None:
    match_id, h_a = _setup_match(client)

    q_res = client.get(f"/api/verify/{match_id}", headers=h_a)
    assert q_res.status_code == 200
    assert len(q_res.json()["questions"]) == 3
    assert q_res.json()["attempts_remaining"] == 3

    # Cannot schedule handover before verification passes
    premature = client.post(
        f"/api/handover/{match_id}",
        headers=h_a,
        json={"pickup_location": "Campus Security Desk", "time_slot": "Today · 5:00 PM – 5:30 PM"},
    )
    assert premature.status_code == 400

    # Wrong answer reduces attempts
    wrong = client.post(
        f"/api/verify/{match_id}",
        headers=h_a,
        json={"answers": ["nothing", "plastic", "red"]},
    )
    assert wrong.status_code == 200
    assert wrong.json()["passed"] is False
    assert wrong.json()["attempts_remaining"] == 2

    # Correct answer passes verification
    right = client.post(
        f"/api/verify/{match_id}",
        headers=h_a,
        json={"answers": ["CS-204", "silver carabiner", "blue notebook"]},
    )
    assert right.status_code == 200
    assert right.json()["passed"] is True

    # Handover scheduling succeeds and returns pickup code
    handover = client.post(
        f"/api/handover/{match_id}",
        headers=h_a,
        json={"pickup_location": "Campus Security Desk — Main Library", "time_slot": "Today · 5:00 PM – 5:30 PM"},
    )
    assert handover.status_code == 200
    assert handover.json()["handover"]["pickup_code"].startswith("FND-")

    # Notifications created for owner
    notifs = client.get("/api/notifications", headers=h_a).json()["notifications"]
    assert len(notifs) >= 2
