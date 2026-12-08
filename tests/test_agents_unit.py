"""Unit tests for agent logic with Gemini (run_adk_json) mocked out."""

from __future__ import annotations

from typing import Any

import pytest

from app.agents import adk_runner, intake_agent, matching_agent, verification_agent
from app.agents.coordinator import Coordinator
from app.agents.matching_agent import MatchingAgent, heuristic_score, heuristic_top_matches
from app.agents.verification_agent import VerificationAgent
from app.firestore_client import InMemoryStore, is_valid_media_path


def _fake_adk(monkeypatch: pytest.MonkeyPatch, module: Any, result: Any) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def fake(**kwargs: Any) -> Any:
        calls.append(kwargs)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(module, "run_adk_json", fake)
    return calls


LOST = {
    "id": "lost_1",
    "type": "lost",
    "owner_uid": "u1",
    "category": "Bag",
    "description": "Navy Herschel backpack",
    "location_building": "Main Library",
    "occurred_at": "2026-12-07T14:00",
    "status": "open",
}
FOUND = {
    "id": "found_1",
    "type": "found",
    "owner_uid": "u2",
    "category": "Bag",
    "description": "Navy backpack Herschel brand",
    "location_building": "Main Library",
    "occurred_at": "2026-12-07T16:00",
    "status": "open",
}
FAR_AWAY = {
    "id": "found_2",
    "type": "found",
    "owner_uid": "u3",
    "category": "Keys",
    "description": "Red car keys",
    "location_building": "Recreation Center",
    "occurred_at": "2026-11-01T09:00",
    "status": "open",
}


def test_extract_json_handles_code_fences() -> None:
    assert adk_runner._extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert adk_runner._extract_json('  {"b": [1, 2]} ') == {"b": [1, 2]}


def test_matching_agent_clamps_scores_and_drops_unknown_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_adk(
        monkeypatch,
        matching_agent,
        {
            "matches": [
                {"candidate_id": "found_1", "score": 150, "explanation": "Same bag."},
                {"candidate_id": "invented_id", "score": 99, "explanation": "Hallucinated."},
                {"candidate_id": "found_2", "score": 10, "explanation": "Too weak."},
                {"candidate_id": "found_2", "score": "not-a-number"},
                "garbage",
            ]
        },
    )
    result = MatchingAgent().find_top_matches(LOST, [FOUND, FAR_AWAY])
    assert [m["candidate_id"] for m in result] == ["found_1"]
    assert result[0]["score"] == 100


def test_matching_agent_never_sends_private_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _fake_adk(monkeypatch, matching_agent, {"matches": []})
    secret = {**FOUND, "hidden_details": "SECRET_CLUE", "clues": "SECRET_CLUE"}
    MatchingAgent().find_top_matches(LOST, [secret])
    assert "SECRET_CLUE" not in calls[0]["prompt"]


def test_heuristic_score_follows_60_20_20_weights() -> None:
    strong = heuristic_score(LOST, FOUND)
    weak = heuristic_score(LOST, FAR_AWAY)
    assert strong["breakdown"]["location"] == 20
    assert strong["breakdown"]["time"] > 15
    assert strong["breakdown"]["description"] <= 60
    assert strong["score"] == sum(strong["breakdown"].values())
    assert weak["score"] < 40
    assert [m["candidate_id"] for m in heuristic_top_matches(LOST, [FOUND, FAR_AWAY])] == ["found_1"]


def test_coordinator_falls_back_when_gemini_fails() -> None:
    class BrokenMatcher:
        def find_top_matches(self, *_: Any) -> list[dict[str, Any]]:
            raise RuntimeError("Gemini quota exceeded")

    db = InMemoryStore()
    db.set_doc("items", FOUND["id"], dict(FOUND))
    db.set_doc("items", LOST["id"], dict(LOST))
    created = Coordinator(matching=BrokenMatcher()).process_new_item(db, dict(LOST))
    assert len(created) == 1
    assert created[0]["found_item_id"] == "found_1"
    logs = db.list_docs("agent_logs")
    assert any("rule-based fallback" in log["summary"] for log in logs)


def test_intake_agent_defaults_unknown_category(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_adk(monkeypatch, intake_agent, {"category": "Spaceship", "color": "Red" * 100})
    result = intake_agent.IntakeAgent().analyze(description="thing")
    assert result["category"] == "Other"
    assert len(result["color"]) <= 80


def test_verification_agent_requires_exactly_three_questions(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_adk(monkeypatch, verification_agent, {"questions": ["Only one?"]})
    with pytest.raises(ValueError):
        VerificationAgent().generate_questions({"category": "Bag"}, "secret")


def test_verification_grade_is_strict_about_types(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_adk(monkeypatch, verification_agent, {"passed": "yes", "correct_count": "lots"})
    result = VerificationAgent().grade_answers(["q"] * 3, ["a"] * 3, "hidden")
    assert result["passed"] is False  # only a real JSON true counts
    assert result["correct_count"] == 0


def test_proof_photo_compare_sends_images_but_not_hidden_details(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _fake_adk(monkeypatch, verification_agent, {"photo_match": True, "confidence": 140, "note": "ok"})
    found = {**FOUND, "hidden_details": "SECRET_CLUE"}
    result = VerificationAgent().compare_proof_photo(
        found, b"proof", "image/png", found_photo=(b"found", "image/jpeg")
    )
    assert result == {"photo_match": True, "confidence": 100, "note": "ok"}
    assert calls[0]["images"] == [(b"proof", "image/png"), (b"found", "image/jpeg")]
    assert "SECRET_CLUE" not in calls[0]["prompt"]


def test_in_memory_store_sorts_numbers_numerically() -> None:
    db = InMemoryStore()
    for i, score in enumerate([88, 100, 9]):
        db.set_doc("matches", str(i), {"id": str(i), "score": score})
    assert [d["score"] for d in db.list_docs("matches", order_by="score")] == [100, 88, 9]


@pytest.mark.parametrize(
    ("path", "ok"),
    [
        ("items/20261208/" + "a" * 32 + ".jpg", True),
        ("items/20261208/../../secrets.json", False),
        ("other/20261208/" + "a" * 32 + ".jpg", False),
        ("items/20261208/" + "a" * 32 + ".exe", False),
    ],
)
def test_media_path_validation(path: str, ok: bool) -> None:
    assert is_valid_media_path(path) is ok
