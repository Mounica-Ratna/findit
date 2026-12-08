"""Coordinator agent orchestrating Intake, Matching, and Notification on item creation."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from app.agents.intake_agent import IntakeAgent
from app.agents.matching_agent import MatchingAgent, heuristic_top_matches
from app.agents.notification_agent import NotificationAgent
from app.agents.verification_agent import VerificationAgent
from app.firestore_client import now_iso

logger = logging.getLogger(__name__)


class Coordinator:
    """Coordinates FindIt's multi-agent pipeline."""

    def __init__(
        self,
        intake: IntakeAgent | None = None,
        matching: MatchingAgent | None = None,
        verification: VerificationAgent | None = None,
        notifier: NotificationAgent | None = None,
    ) -> None:
        self.intake = intake or IntakeAgent()
        self.matching = matching or MatchingAgent()
        self.verification = verification or VerificationAgent()
        self.notifier = notifier or NotificationAgent()

    def _log(self, db: Any, agent_name: str, action: str, summary: str) -> None:
        log_id = uuid.uuid4().hex
        db.set_doc(
            "agent_logs",
            log_id,
            {
                "id": log_id,
                "agent_name": agent_name,
                "action": action,
                "summary": summary,
                "created_at": now_iso(),
            },
        )

    def process_new_item(self, db: Any, item: dict[str, Any]) -> list[dict[str, Any]]:
        """Run intake enrichment (if needed), match against opposite items, and notify owners."""
        item_type = item["type"]
        opposite_type = "found" if item_type == "lost" else "lost"

        if not item.get("description") and item.get("color"):
            item["description"] = f"{item.get('color', '')} {item.get('brand', '')} {item.get('category', '')}".strip()

        self._log(
            db,
            "IntakeAgent",
            "item_registered",
            f"Registered {item_type} {item.get('category', 'item')} at {item.get('location_building', 'campus')}.",
        )

        candidates = db.list_docs(
            "items",
            filters=[("type", "==", opposite_type)],
            order_by="created_at",
            descending=True,
            limit=25,
        )
        candidates = [c for c in candidates if c.get("status") not in {"collected", "closed"}]

        if not candidates:
            return []

        try:
            top_matches = self.matching.find_top_matches(item, candidates)
            mode = "Gemini"
        except Exception:  # noqa: BLE001 - any AI failure must not lose the user's report
            logger.exception("MatchingAgent failed for %s; using rule-based fallback.", item["id"])
            top_matches = heuristic_top_matches(item, candidates)
            mode = "rule-based fallback"
        self._log(
            db,
            "MatchingAgent",
            "match_search",
            f"Evaluated {len(candidates)} candidates for {item['id']} ({mode}); found {len(top_matches)} match(es).",
        )

        created_matches: list[dict[str, Any]] = []
        candidate_map = {c["id"]: c for c in candidates}

        for m in top_matches:
            cand = candidate_map.get(m["candidate_id"])
            if not cand:
                continue
            lost_item = item if item_type == "lost" else cand
            found_item = cand if item_type == "lost" else item

            match_id = f"{lost_item['id']}__{found_item['id']}"
            match_doc = {
                "id": match_id,
                "lost_item_id": lost_item["id"],
                "found_item_id": found_item["id"],
                "lost_owner_uid": lost_item["owner_uid"],
                "found_owner_uid": found_item["owner_uid"],
                "score": m["score"],
                "score_breakdown": m.get("breakdown", {}),
                "explanation": m["explanation"],
                "status": "suggested",
                "created_at": now_iso(),
            }
            db.set_doc("matches", match_id, match_doc)
            created_matches.append(match_doc)

            if lost_item.get("status") == "open":
                db.set_doc("items", lost_item["id"], {"status": "suggested"}, merge=True)

            self.notifier.notify(
                db,
                user_uid=lost_item["owner_uid"],
                title=f"Potential match ({m['score']}%)",
                body=f"A found {found_item.get('category', 'item')} at {found_item.get('location_building', 'campus')} may be yours.",
                link="/matches",
            )
            self._log(
                db,
                "NotificationAgent",
                "match_notified",
                f"Notified owner of lost item {lost_item['id']} about match {match_id}.",
            )

        return created_matches
