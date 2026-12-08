"""Item reporting, photo analysis, and public home feed routes."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status

from app.agents.coordinator import Coordinator
from app.agents.intake_agent import IntakeAgent
from app.auth import AuthenticatedUser, get_current_user, get_db
from app.config import ALLOWED_IMAGE_TYPES, get_settings
from app.firestore_client import now_iso, upload_photo_to_storage
from app.rate_limit import rate_limit
from app.schemas import FoundItemCreate, LostItemCreate

router = APIRouter(prefix="/api", tags=["items"])
logger = logging.getLogger(__name__)


def _get_coordinator(request: Request) -> Coordinator:
    return getattr(request.app.state, "coordinator", None) or Coordinator()


def _get_intake(request: Request) -> IntakeAgent:
    return getattr(request.app.state, "intake_agent", None) or IntakeAgent()


@router.get("/home", dependencies=[Depends(rate_limit)])
def get_home_feed(db: Any = Depends(get_db)) -> dict[str, Any]:
    """Return public campus stats and recently found items (no private details)."""
    all_items = db.list_docs("items", order_by="created_at", descending=True, limit=100)
    returned_count = sum(1 for i in all_items if i.get("status") == "collected")
    active_count = sum(1 for i in all_items if i.get("status") not in {"collected", "closed"})
    found_items = [
        {
            "id": i["id"],
            "category": i.get("category", "Other"),
            "title": i.get("description") or f"{i.get('color', '')} {i.get('brand', '')} {i.get('category', 'Item')}".strip(),
            "location_building": i.get("location_building", ""),
            "occurred_at": i.get("occurred_at", ""),
            "photo_url": i.get("photo_url") or "/static/img/placeholder-item.svg",
            "status": i.get("status", "open"),
        }
        for i in all_items
        if i.get("type") == "found" and i.get("status") not in {"collected", "closed"}
    ][:6]

    return {
        "stats": {
            "items_returned": returned_count,
            "active_reports": active_count,
            "avg_match_label": "AI-Matched" if all_items else "Ready",
        },
        "recent_found": found_items,
    }


@router.post("/items/analyze-photo", dependencies=[Depends(rate_limit)])
async def analyze_item_photo(
    request: Request,
    photo: UploadFile = File(...),
    description: str = Form(default=""),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Validate and upload photo to Cloud Storage, then run IntakeAgent."""
    settings = get_settings()
    if photo.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported image type. Please upload JPEG, PNG, or WebP.",
        )
    data = await photo.read()
    if not data or len(data) > settings.max_upload_bytes:
        max_mb = settings.max_upload_bytes // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Image must be non-empty and under {max_mb} MB.",
        )

    uploader = getattr(request.app.state, "photo_uploader", None) or upload_photo_to_storage
    try:
        photo_url = uploader(data, photo.content_type, photo.filename or "item.jpg", settings)
    except Exception:  # noqa: BLE001 - Storage may be unavailable (e.g. no bucket); AI still runs
        logger.exception("Photo upload failed; continuing without a stored photo.")
        photo_url = ""
    try:
        intake: dict[str, str] | None = _get_intake(request).analyze(
            description=description,
            image_bytes=data,
            image_mime=photo.content_type,
        )
    except Exception:  # noqa: BLE001 - photo is saved; user can fill the form manually
        logger.exception("IntakeAgent failed; returning photo without AI suggestions.")
        intake = None
    return {
        "photo_url": photo_url,
        "intake": intake,
        "ai_available": intake is not None,
        "photo_stored": bool(photo_url),
        "uploaded_by": user.uid,
    }


@router.post("/items/lost", status_code=status.HTTP_201_CREATED, dependencies=[Depends(rate_limit)])
def create_lost_item(
    payload: LostItemCreate,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Create a lost item report, store private clues separately, and run Coordinator."""
    item_id = f"lost_{uuid.uuid4().hex[:12]}"
    item_doc = {
        "id": item_id,
        "type": "lost",
        "owner_uid": user.uid,
        "category": payload.category,
        "description": payload.description,
        "color": "",
        "brand": "",
        "visible_text": "",
        "location_building": payload.location_building,
        "location_detail": payload.location_detail,
        "lat": payload.lat,
        "lng": payload.lng,
        "occurred_at": payload.occurred_at,
        "storage_location": "",
        "photo_url": payload.photo_url or "/static/img/placeholder-item.svg",
        "status": "open",
        "created_at": now_iso(),
    }
    db.set_doc("items", item_id, item_doc)
    db.set_doc(
        "private_details",
        item_id,
        {
            "item_id": item_id,
            "owner_uid": user.uid,
            "item_type": "lost",
            "clues": payload.private_clues,
            "created_at": now_iso(),
        },
    )

    matches = _get_coordinator(request).process_new_item(db, item_doc)
    return {"item": item_doc, "matches_created": len(matches)}


@router.post("/items/found", status_code=status.HTTP_201_CREATED, dependencies=[Depends(rate_limit)])
def create_found_item(
    payload: FoundItemCreate,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Create a found item report, store finder's hidden details backend-only, and run Coordinator."""
    item_id = f"found_{uuid.uuid4().hex[:12]}"
    summary = payload.description.strip() or f"{payload.color} {payload.brand} {payload.category}".strip()
    item_doc = {
        "id": item_id,
        "type": "found",
        "owner_uid": user.uid,
        "category": payload.category,
        "description": summary,
        "color": payload.color,
        "brand": payload.brand,
        "visible_text": payload.visible_text,
        "location_building": payload.location_building,
        "location_detail": payload.location_detail,
        "lat": payload.lat,
        "lng": payload.lng,
        "occurred_at": payload.occurred_at,
        "storage_location": payload.storage_location,
        "photo_url": payload.photo_url or "/static/img/placeholder-item.svg",
        "status": "open",
        "created_at": now_iso(),
    }
    db.set_doc("items", item_id, item_doc)
    db.set_doc(
        "private_details",
        item_id,
        {
            "item_id": item_id,
            "owner_uid": user.uid,
            "item_type": "found",
            "clues": payload.hidden_details,
            "created_at": now_iso(),
        },
    )

    matches = _get_coordinator(request).process_new_item(db, item_doc)
    return {"item": item_doc, "matches_created": len(matches)}


@router.get("/items/mine", dependencies=[Depends(rate_limit)])
def list_my_items(
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return items reported by the signed-in user (never includes private_details)."""
    items = db.list_docs(
        "items",
        filters=[("owner_uid", "==", user.uid)],
        order_by="created_at",
        descending=True,
    )
    return {"items": items}
