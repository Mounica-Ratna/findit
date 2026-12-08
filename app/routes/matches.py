"""Match listing and admin-only manual matching routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.agents.coordinator import Coordinator
from app.auth import AuthenticatedUser, get_current_user, get_db, require_admin
from app.rate_limit import rate_limit

router = APIRouter(prefix="/api/matches", tags=["matches"])


@router.get("", dependencies=[Depends(rate_limit)])
def list_my_matches(
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return AI matches for the signed-in user's lost items."""
    matches = db.list_docs(
        "matches",
        filters=[("lost_owner_uid", "==", user.uid)],
        order_by="score",
        descending=True,
    )
    enriched: list[dict[str, Any]] = []
    for m in matches:
        lost_item = db.get_doc("items", m["lost_item_id"]) or {}
        found_item = db.get_doc("items", m["found_item_id"]) or {}
        enriched.append(
            {
                "id": m["id"],
                "score": m.get("score", 0),
                "score_breakdown": m.get("score_breakdown", {}),
                "explanation": m.get("explanation", ""),
                "status": m.get("status", "suggested"),
                "created_at": m.get("created_at", ""),
                "lost_item": {
                    "id": lost_item.get("id", m["lost_item_id"]),
                    "category": lost_item.get("category", ""),
                    "description": lost_item.get("description", ""),
                    "location_building": lost_item.get("location_building", ""),
                    "occurred_at": lost_item.get("occurred_at", ""),
                    "photo_url": lost_item.get("photo_url") or "/static/img/placeholder-item.svg",
                },
                "found_item": {
                    "id": found_item.get("id", m["found_item_id"]),
                    "category": found_item.get("category", ""),
                    "description": found_item.get("description", ""),
                    "location_building": found_item.get("location_building", ""),
                    "occurred_at": found_item.get("occurred_at", ""),
                    "photo_url": found_item.get("photo_url") or "/static/img/placeholder-item.svg",
                },
            }
        )
    return {"matches": enriched}


@router.post("/run/{item_id}", dependencies=[Depends(rate_limit)])
def admin_run_matching(
    item_id: str,
    request: Request,
    admin: AuthenticatedUser = Depends(require_admin),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Admin-only endpoint to re-run the Coordinator matching pipeline for an item."""
    item = db.get_doc("items", item_id)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")
    coordinator = getattr(request.app.state, "coordinator", None) or Coordinator()
    created = coordinator.process_new_item(db, item)
    return {"triggered_by": admin.uid, "matches_created": len(created), "matches": created}
