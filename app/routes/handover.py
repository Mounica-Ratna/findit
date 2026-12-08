"""Handover scheduling routes after successful ownership verification."""

from __future__ import annotations

import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.agents.notification_agent import NotificationAgent
from app.auth import AuthenticatedUser, get_current_user, get_db
from app.config import HANDOVER_TIME_SLOTS
from app.firestore_client import now_iso
from app.rate_limit import rate_limit
from app.schemas import HandoverScheduleRequest

router = APIRouter(prefix="/api/handover", tags=["handover"])


@router.get("/{match_id}", dependencies=[Depends(rate_limit)])
def get_handover(
    match_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return handover status, pickup location, time slots, and pickup code."""
    match = db.get_doc("matches", match_id)
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")
    if user.uid not in {match.get("lost_owner_uid"), match.get("found_owner_uid")} and user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    found_item = db.get_doc("items", match["found_item_id"]) or {}
    verif = db.get_doc("verifications", match_id) or {}
    handover = db.get_doc("handovers", match_id)

    default_location = (
        "Campus Security Desk — Main Library"
        if found_item.get("storage_location") == "security_desk"
        else f"{found_item.get('location_building', 'Campus Security Desk')} (Finder coordination)"
    )

    return {
        "match_id": match_id,
        "verified": bool(verif.get("passed", False)),
        "item_title": found_item.get("description") or found_item.get("category", "Found item"),
        "default_location": default_location,
        "time_slots": HANDOVER_TIME_SLOTS,
        "handover": handover,
        "match_status": match.get("status", "suggested"),
    }


@router.post("/{match_id}", dependencies=[Depends(rate_limit)])
def schedule_handover(
    match_id: str,
    payload: HandoverScheduleRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Schedule pickup location and time slot once ownership is verified."""
    match = db.get_doc("matches", match_id)
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")
    if match.get("lost_owner_uid") != user.uid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the verified owner can schedule pickup.")

    verif = db.get_doc("verifications", match_id)
    if not verif or not verif.get("passed"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ownership must be verified before scheduling handover.",
        )

    existing = db.get_doc("handovers", match_id)
    pickup_code = existing.get("pickup_code") if existing else f"FND-{secrets.randbelow(9000) + 1000}"
    handover_doc = {
        "match_id": match_id,
        "owner_uid": user.uid,
        "pickup_location": payload.pickup_location,
        "time_slot": payload.time_slot,
        "pickup_code": pickup_code,
        "status": "scheduled",
        "updated_at": now_iso(),
    }
    db.set_doc("handovers", match_id, handover_doc)
    db.set_doc("matches", match_id, {"status": "handover_scheduled"}, merge=True)
    db.set_doc("items", match["lost_item_id"], {"status": "handover_scheduled"}, merge=True)
    db.set_doc("items", match["found_item_id"], {"status": "handover_scheduled"}, merge=True)

    NotificationAgent().notify(
        db,
        user_uid=user.uid,
        title="Handover scheduled",
        body=f"Pickup code {pickup_code} at {payload.pickup_location} ({payload.time_slot}).",
        link=f"/handover/{match_id}",
    )

    return {"handover": handover_doc}
