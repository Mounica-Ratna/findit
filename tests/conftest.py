"""Shared pytest fixtures with mocked Firebase Auth, Firestore, and Gemini ADK agents."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agents.coordinator import Coordinator
from app.firestore_client import InMemoryStore
from app.main import app


class FakeIntakeAgent:
    def analyze(self, description: str = "", image_bytes: bytes | None = None, image_mime: str | None = None) -> dict[str, str]:
        return {
            "category": "Bag",
            "color": "Navy Blue",
            "brand": "Herschel",
            "visible_text": "Herschel",
            "summary": description or "Navy Blue Herschel Bag",
        }


class FakeMatchingAgent:
    def find_top_matches(self, target_item: dict[str, Any], candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        results = []
        for c in candidates:
            if c.get("category") == target_item.get("category"):
                results.append(
                    {
                        "candidate_id": c["id"],
                        "score": 88,
                        "breakdown": {"description": 52, "time": 18, "location": 18},
                        "explanation": "Same category, color/brand description, and campus building.",
                    }
                )
        return results[:3]


class FakeVerificationAgent:
    def generate_questions(self, found_item: dict[str, Any], found_hidden_details: str) -> list[str]:
        return [
            "What sticker or note is inside the front pocket?",
            "What item is clipped to the zipper?",
            "What color is the notebook inside?",
        ]

    def grade_answers(
        self,
        questions: list[str],
        claimant_answers: list[str],
        found_hidden_details: str,
        lost_private_clues: str = "",
    ) -> dict[str, Any]:
        joined = " ".join(claimant_answers).lower()
        correct = sum(1 for clue in ("cs-204", "carabiner", "notebook") if clue in joined)
        passed = correct >= 2
        return {
            "passed": passed,
            "correct_count": correct,
            "feedback": "Answers verified." if passed else "Answers did not match hidden details.",
        }

    def compare_proof_photo(
        self,
        found_item: dict[str, Any],
        proof_bytes: bytes,
        proof_mime: str,
        found_photo: tuple[bytes, str] | None = None,
    ) -> dict[str, Any]:
        self.last_found_photo = found_photo
        matched = proof_bytes.startswith(b"same-item")
        return {"photo_match": matched, "confidence": 92 if matched else 20, "note": "Fake vision result."}


TOKENS = {
    "token-student-a": {"uid": "student-a", "email": "alice@example.com", "name": "Alice"},
    "token-student-b": {"uid": "student-b", "email": "bob@example.com", "name": "Bob"},
    "token-admin": {"uid": "admin-1", "email": "admin@example.com", "name": "Admin User"},
}


@pytest.fixture()
def store() -> InMemoryStore:
    return InMemoryStore()


@pytest.fixture()
def client(store: InMemoryStore, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("ADMIN_EMAILS", "admin@example.com")
    app.state.store = store
    app.state.disable_rate_limit = True
    app.state.token_verifier = lambda tok: _verify_test_token(tok)
    app.state.photo_uploader = lambda data, ctype, fname, cfg: "https://storage.googleapis.com/demo/item.jpg"
    app.state.intake_agent = FakeIntakeAgent()
    app.state.verification_agent = FakeVerificationAgent()
    app.state.media_loader = lambda url: (b"found-photo", "image/jpeg") if url.startswith("/media/") else None
    app.state.coordinator = Coordinator(
        intake=FakeIntakeAgent(),
        matching=FakeMatchingAgent(),
        verification=FakeVerificationAgent(),
    )
    return TestClient(app)


def _verify_test_token(token: str) -> dict[str, Any]:
    if token not in TOKENS:
        from fastapi import HTTPException, status

        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    return TOKENS[token]
