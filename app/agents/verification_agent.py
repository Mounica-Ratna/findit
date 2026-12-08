"""VerificationAgent: generates 3 questions from found item hidden details and grades answers."""

from __future__ import annotations

import json
from typing import Any

from app.agents.adk_runner import run_adk_json

QUESTIONS_INSTRUCTION = (
    "You are VerificationAgent for FindIt. Given the FINDER's private hidden details about a found item, "
    "generate exactly 3 specific ownership verification questions that only the true owner would know. "
    "CRITICAL: Never reveal or leak the hidden answers inside the question text. "
    'Return ONLY valid JSON: {"questions": ["Question 1?", "Question 2?", "Question 3?"]}.'
)

GRADE_INSTRUCTION = (
    "You are VerificationAgent for FindIt. Grade the claimant's 3 answers against the found item's "
    "hidden details (and optionally the lost report's private clues). Be fair to minor phrasing differences "
    "(e.g., 'silver clip' vs 'silver carabiner'). Require at least 2 of 3 answers to substantially match "
    "for ownership to pass. Return ONLY valid JSON: "
    '{"passed": true, "correct_count": 3, "feedback": "Short non-leaking feedback message."}. '
    "Never reveal the hidden details in feedback."
)


PROOF_PHOTO_INSTRUCTION = (
    "You are VerificationAgent for FindIt. A claimant uploaded a proof photo (for example an older photo "
    "of them with the item, or of the item at home). Compare it with the found item's public description "
    "and, if provided, the finder's photo of the found item. Decide whether the proof photo shows the SAME "
    "physical item (same model, color, wear, stickers, damage), not just a similar product. "
    'Return ONLY valid JSON: {"photo_match": true, "confidence": 85, "note": "Short neutral reason."}. '
    "confidence is 0-100. Never describe private or hidden details in the note."
)

PHOTO_PASS_CONFIDENCE = 80


class VerificationAgent:
    """Generates 3 verification questions and evaluates claimant answers."""

    def generate_questions(self, found_item: dict[str, Any], found_hidden_details: str) -> list[str]:
        prompt = (
            f"Found item category: {found_item.get('category', 'Item')}\n"
            f"Found item summary: {found_item.get('description', '')}\n"
            f"Finder's hidden details: {found_hidden_details}\n"
            "Generate 3 non-leaking verification questions."
        )
        raw = run_adk_json(
            agent_name="VerificationAgent",
            instruction=QUESTIONS_INSTRUCTION,
            prompt=prompt,
        )
        raw_questions = raw.get("questions") if isinstance(raw, dict) else None
        questions = [str(q).strip() for q in (raw_questions or []) if str(q).strip()]
        if len(questions) != 3:
            raise ValueError("VerificationAgent must return exactly 3 questions.")
        return questions

    def grade_answers(
        self,
        questions: list[str],
        claimant_answers: list[str],
        found_hidden_details: str,
        lost_private_clues: str = "",
    ) -> dict[str, Any]:
        payload = {
            "questions": questions,
            "claimant_answers": claimant_answers,
            "found_hidden_details": found_hidden_details,
            "lost_private_clues": lost_private_clues,
        }
        raw = run_adk_json(
            agent_name="VerificationAgent",
            instruction=GRADE_INSTRUCTION,
            prompt=json.dumps(payload),
        )
        try:
            correct_count = max(0, min(3, int(raw.get("correct_count", 0))))
        except (TypeError, ValueError):
            correct_count = 0
        return {
            "passed": raw.get("passed") is True,
            "correct_count": correct_count,
            "feedback": str(raw.get("feedback", "")).strip()[:300],
        }

    def compare_proof_photo(
        self,
        found_item: dict[str, Any],
        proof_bytes: bytes,
        proof_mime: str,
        found_photo: tuple[bytes, str] | None = None,
    ) -> dict[str, Any]:
        """Use Gemini vision to judge whether the claimant's proof photo shows the found item.

        Only the public description and photos are sent; private hidden details never are.
        """
        prompt = (
            f"Found item category: {found_item.get('category', 'Item')}\n"
            f"Found item public description: {found_item.get('description', '')}\n"
            f"Color: {found_item.get('color', '')}; brand: {found_item.get('brand', '')}\n"
            "Image 1 is the claimant's proof photo."
            + (" Image 2 is the finder's photo of the found item." if found_photo else "")
        )
        images: list[tuple[bytes, str]] = [(proof_bytes, proof_mime)]
        if found_photo:
            images.append(found_photo)
        raw = run_adk_json(
            agent_name="VerificationAgent",
            instruction=PROOF_PHOTO_INSTRUCTION,
            prompt=prompt,
            images=images,
        )
        try:
            confidence = max(0, min(100, int(raw.get("confidence", 0))))
        except (TypeError, ValueError):
            confidence = 0
        return {
            "photo_match": raw.get("photo_match") is True,
            "confidence": confidence,
            "note": str(raw.get("note", "")).strip()[:200],
        }
