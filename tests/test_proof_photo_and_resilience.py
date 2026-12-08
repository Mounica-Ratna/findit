"""Proof-photo verification, AI-outage resilience, and input validation through the API."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from app.agents.coordinator import Coordinator
from app.main import app

H_A = {"Authorization": "Bearer token-student-a"}
H_B = {"Authorization": "Bearer token-student-b"}
PHOTO_URL = "/media/items/20261208/" + "b" * 32 + ".jpg"


def _report_pair(client: TestClient, found_photo: str = "") -> str:
    client.post(
        "/api/items/lost",
        headers=H_A,
        json={
            "category": "Bag",
            "description": "Navy backpack",
            "location_building": "Main Library",
            "occurred_at": "2026-12-07T14:00",
            "private_clues": "CS-204 sticky note",
        },
    )
    res = client.post(
        "/api/items/found",
        headers=H_B,
        json={
            "category": "Bag",
            "description": "Navy backpack",
            "location_building": "Main Library",
            "occurred_at": "2026-12-07T16:00",
            "hidden_details": "CS-204 sticky note, silver carabiner, blue notebook",
            "photo_url": found_photo,
        },
    )
    assert res.status_code == 201
    match_id = client.get("/api/matches", headers=H_A).json()["matches"][0]["id"]
    assert client.get(f"/api/verify/{match_id}", headers=H_A).status_code == 200
    return match_id


def _upload_proof(client: TestClient, match_id: str, data: bytes, headers: dict[str, str] = H_A) -> Any:
    return client.post(
        f"/api/verify/{match_id}/proof-photo",
        headers=headers,
        files={"proof_photo": ("proof.jpg", data, "image/jpeg")},
    )


def test_strong_proof_photo_lets_one_correct_answer_pass(client: TestClient) -> None:
    match_id = _report_pair(client, found_photo=PHOTO_URL)
    photo = _upload_proof(client, match_id, b"same-item-bytes")
    assert photo.status_code == 200
    assert photo.json()["photo_match"] is True
    # The finder's stored photo was loaded and passed to the vision check.
    assert app.state.verification_agent.last_found_photo == (b"found-photo", "image/jpeg")

    res = client.post(f"/api/verify/{match_id}", headers=H_A, json={"answers": ["CS-204", "no idea", "no idea"]})
    assert res.json()["passed"] is True
    assert "proof photo" in res.json()["feedback"]


def test_without_proof_photo_one_correct_answer_fails(client: TestClient) -> None:
    match_id = _report_pair(client)
    res = client.post(f"/api/verify/{match_id}", headers=H_A, json={"answers": ["CS-204", "no idea", "no idea"]})
    assert res.json()["passed"] is False
    assert res.json()["attempts_remaining"] == 2


def test_weak_proof_photo_does_not_help(client: TestClient) -> None:
    match_id = _report_pair(client)
    assert _upload_proof(client, match_id, b"different-item").json()["photo_match"] is False
    res = client.post(f"/api/verify/{match_id}", headers=H_A, json={"answers": ["CS-204", "x", "y"]})
    assert res.json()["passed"] is False


def test_proof_photo_validation_and_ownership(client: TestClient) -> None:
    match_id = _report_pair(client)
    bad_type = client.post(
        f"/api/verify/{match_id}/proof-photo",
        headers=H_A,
        files={"proof_photo": ("x.txt", b"hello", "text/plain")},
    )
    assert bad_type.status_code == 400
    assert _upload_proof(client, match_id, b"same-item", headers=H_B).status_code == 403
    assert _upload_proof(client, match_id, b"same-item", headers={}).status_code == 401
    for _ in range(3):
        assert _upload_proof(client, match_id, b"other").status_code == 200
    assert _upload_proof(client, match_id, b"other").status_code == 400  # photo check limit


def test_ai_outage_does_not_use_up_an_attempt(client: TestClient) -> None:
    match_id = _report_pair(client)

    class DownVerifier:
        def grade_answers(self, **_: Any) -> dict[str, Any]:
            raise RuntimeError("Gemini unavailable")

    working = app.state.verification_agent
    app.state.verification_agent = DownVerifier()
    res = client.post(f"/api/verify/{match_id}", headers=H_A, json={"answers": ["a", "b", "c"]})
    assert res.status_code == 503
    app.state.verification_agent = working
    assert client.get(f"/api/verify/{match_id}", headers=H_A).json()["attempts_remaining"] == 3


def test_report_still_saved_and_matched_when_gemini_matching_fails(client: TestClient) -> None:
    class BrokenMatcher:
        def find_top_matches(self, *_: Any) -> list[dict[str, Any]]:
            raise RuntimeError("Gemini unavailable")

    app.state.coordinator = Coordinator(matching=BrokenMatcher())
    match_id = _report_pair(client)
    assert match_id.startswith("lost_")


def test_photo_analysis_survives_intake_failure(client: TestClient) -> None:
    class BrokenIntake:
        def analyze(self, **_: Any) -> dict[str, str]:
            raise RuntimeError("Gemini unavailable")

    app.state.intake_agent = BrokenIntake()
    res = client.post(
        "/api/items/analyze-photo",
        headers=H_A,
        files={"photo": ("bag.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    )
    assert res.status_code == 200
    assert res.json()["intake"] is None
    assert res.json()["ai_available"] is False


def test_external_photo_urls_are_rejected(client: TestClient) -> None:
    for bad in ["https://evil.example/track.png", "javascript:alert(1)", "/media/items/../../x"]:
        res = client.post(
            "/api/items/lost",
            headers=H_A,
            json={
                "category": "Bag",
                "description": "Navy backpack",
                "location_building": "Main Library",
                "occurred_at": "2026-12-07T14:00",
                "private_clues": "clue",
                "photo_url": bad,
            },
        )
        assert res.status_code == 422, bad


def test_media_route_serves_only_valid_paths(client: TestClient) -> None:
    ok = client.get(PHOTO_URL)
    assert ok.status_code == 200
    assert ok.headers["content-type"] == "image/jpeg"
    assert client.get("/media/items/20261208/notvalid.jpg").status_code == 404


def test_every_page_renders(client: TestClient) -> None:
    pages = [
        "/", "/home", "/signin", "/forgot-password", "/profile", "/report-lost", "/report-found",
        "/matches", "/verify/abc", "/handover/abc", "/admin", "/states",
    ]
    for path in pages:
        res = client.get(path)
        assert res.status_code == 200, path
        assert "Skip to main content" in res.text, path
    missing = client.get("/does-not-exist")
    assert missing.status_code == 404
    assert "text/html" in missing.headers["content-type"]


def test_photo_analysis_survives_storage_outage(client: TestClient) -> None:
    def broken_upload(*_: Any) -> str:
        raise RuntimeError("Bucket does not exist")

    app.state.photo_uploader = broken_upload
    res = client.post(
        "/api/items/analyze-photo",
        headers=H_A,
        files={"photo": ("bag.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    )
    assert res.status_code == 200
    assert res.json()["photo_stored"] is False
    assert res.json()["intake"]["category"] == "Bag"
