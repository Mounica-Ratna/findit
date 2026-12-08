"""IntakeAgent: extracts structured item attributes from photo and/or description."""

from __future__ import annotations

from typing import Any

from app.agents.adk_runner import run_adk_json
from app.config import ITEM_CATEGORIES

INTAKE_INSTRUCTION = (
    "You are IntakeAgent for FindIt, a campus Lost & Found platform. "
    "Analyze the provided item photo and/or description and return ONLY valid JSON with keys: "
    '"category" (must be one of: ' + ", ".join(ITEM_CATEGORIES) + "), "
    '"color" (string), "brand" (string), "visible_text" (string), "summary" (short 1-sentence description). '
    "Never invent ID numbers or private information."
)


class IntakeAgent:
    """Extracts validated item metadata using Gemini via Google ADK."""

    def analyze(
        self,
        description: str = "",
        image_bytes: bytes | None = None,
        image_mime: str | None = None,
    ) -> dict[str, str]:
        prompt = (
            f"Description from user: {description or 'None provided'}.\n"
            "Extract category, color, brand, visible_text, and summary as JSON."
        )
        raw: Any = run_adk_json(
            agent_name="IntakeAgent",
            instruction=INTAKE_INSTRUCTION,
            prompt=prompt,
            image_bytes=image_bytes,
            image_mime=image_mime,
        )
        if not isinstance(raw, dict):
            raw = {}
        category = str(raw.get("category", "Other")).strip()
        if category not in ITEM_CATEGORIES:
            category = "Other"
        return {
            "category": category,
            "color": str(raw.get("color", "")).strip()[:80],
            "brand": str(raw.get("brand", "")).strip()[:100],
            "visible_text": str(raw.get("visible_text", "")).strip()[:200],
            "summary": str(raw.get("summary", description or "Campus item")).strip()[:300],
        }
