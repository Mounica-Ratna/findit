"""MatchingAgent: scores lost vs found items (60% description/image, 20% time, 20% location)."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from app.agents.adk_runner import run_adk_json

MATCHING_INSTRUCTION = (
    "You are MatchingAgent for FindIt. Compare a target lost or found item against candidate "
    "opposite-type items. Score each candidate from 0 to 100 using exact weights: "
    "description & visual attributes similarity = 60%, time proximity = 20%, location proximity = 20%. "
    "Return ONLY valid JSON: "
    '{"matches": [{"candidate_id": "...", "score": 87, '
    '"breakdown": {"description": 52, "time": 18, "location": 17}, '
    '"explanation": "1-2 concise sentences explaining why they match."}]} '
    "Return at most the top 3 matches with score >= 40, sorted descending by score."
)


MIN_SCORE = 40
_WORD_RE = re.compile(r"[a-z0-9]+")
_STOP_WORDS = frozenset({"a", "an", "the", "with", "and", "of", "in", "on", "my", "for", "to"})


def _tokens(item: dict[str, Any]) -> set[str]:
    text = " ".join(
        str(item.get(k) or "") for k in ("category", "description", "color", "brand", "visible_text")
    ).lower()
    return {w for w in _WORD_RE.findall(text) if w not in _STOP_WORDS}


def _parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed.replace(tzinfo=None)


def heuristic_score(target: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Deterministic 60/20/20 score used when Gemini is unavailable (no network, no AI)."""
    a, b = _tokens(target), _tokens(candidate)
    overlap = len(a & b) / len(a | b) if (a | b) else 0.0
    same_category = target.get("category") == candidate.get("category")
    description = round(60 * min(1.0, overlap + (0.3 if same_category else 0.0)))

    t1, t2 = _parse_time(target.get("occurred_at")), _parse_time(candidate.get("occurred_at"))
    if t1 and t2:
        hours = abs((t1 - t2).total_seconds()) / 3600
        time_score = round(20 * max(0.0, 1 - hours / 72))  # full marks same moment, 0 after 3 days
    else:
        time_score = 0

    location = 20 if target.get("location_building") == candidate.get("location_building") else 0
    return {
        "candidate_id": candidate.get("id"),
        "score": description + time_score + location,
        "breakdown": {"description": description, "time": time_score, "location": location},
        "explanation": "Rule-based match on shared description words, time and building (AI matching unavailable).",
    }


def heuristic_top_matches(target: dict[str, Any], candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return the top 3 deterministic matches with score >= MIN_SCORE."""
    scored = [heuristic_score(target, c) for c in candidates if c.get("id")]
    scored = [m for m in scored if m["score"] >= MIN_SCORE]
    scored.sort(key=lambda m: m["score"], reverse=True)
    return scored[:3]


class MatchingAgent:
    """Finds top 3 matches with weighted scoring and explanations."""

    def find_top_matches(
        self,
        target_item: dict[str, Any],
        candidates: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if not candidates:
            return []

        def _public_view(item: dict[str, Any]) -> dict[str, Any]:
            return {
                "id": item.get("id"),
                "type": item.get("type"),
                "category": item.get("category"),
                "description": item.get("description"),
                "color": item.get("color"),
                "brand": item.get("brand"),
                "visible_text": item.get("visible_text"),
                "location_building": item.get("location_building"),
                "location_detail": item.get("location_detail"),
                "occurred_at": item.get("occurred_at"),
            }

        prompt = (
            f"Target item:\n{json.dumps(_public_view(target_item))}\n\n"
            f"Candidate items:\n{json.dumps([_public_view(c) for c in candidates[:20]])}\n\n"
            "Return the top 3 matches as JSON."
        )
        raw = run_adk_json(
            agent_name="MatchingAgent",
            instruction=MATCHING_INSTRUCTION,
            prompt=prompt,
        )
        matches = raw.get("matches", []) if isinstance(raw, dict) else []
        if not isinstance(matches, list):
            matches = []
        valid_ids = {c.get("id") for c in candidates}
        cleaned: list[dict[str, Any]] = []
        for m in matches:
            if not isinstance(m, dict):
                continue
            cid = m.get("candidate_id")
            if cid not in valid_ids:
                continue
            try:
                score = max(0, min(100, int(round(float(m.get("score", 0))))))
            except (TypeError, ValueError):
                continue
            if score < MIN_SCORE:
                continue
            cleaned.append(
                {
                    "candidate_id": cid,
                    "score": score,
                    "breakdown": m.get("breakdown", {}),
                    "explanation": str(m.get("explanation", "Potential match based on item details.")).strip(),
                }
            )
        cleaned.sort(key=lambda x: x["score"], reverse=True)
        return cleaned[:3]
