"""User profile, preferences, and account deletion routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.auth import AuthenticatedUser, get_current_user, get_db
from app.rate_limit import rate_limit
from app.schemas import ProfileUpdate

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", dependencies=[Depends(rate_limit)])
def get_profile(
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return the signed-in user's profile and their reported items."""
    user_doc = db.get_doc("users", user.uid) or {}
    my_items = db.list_docs(
        "items",
        filters=[("owner_uid", "==", user.uid)],
        order_by="created_at",
        descending=True,
    )
    return {
        "user": {
            "uid": user.uid,
            "email": user.email,
            "display_name": user.display_name,
            "photo_url": user.photo_url,
            "role": user.role,
            "email_notifications": bool(user_doc.get("email_notifications", True)),
        },
        "reports": my_items,
    }


@router.patch("", dependencies=[Depends(rate_limit)])
def update_profile(
    payload: ProfileUpdate,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Update user notification preferences."""
    db.set_doc(
        "users",
        user.uid,
        {"email_notifications": payload.email_notifications},
        merge=True,
    )
    return {"email_notifications": payload.email_notifications}


@router.delete("", dependencies=[Depends(rate_limit)])
def delete_my_account_data(
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Delete the user's reports, private details, notifications, and profile."""
    my_items = db.list_docs("items", filters=[("owner_uid", "==", user.uid)])
    for item in my_items:
        db.delete_doc("private_details", item["id"])
        db.delete_doc("items", item["id"])

    my_notifs = db.list_docs("notifications", filters=[("user_uid", "==", user.uid)])
    for notif in my_notifs:
        db.delete_doc("notifications", notif["id"])

    db.delete_doc("users", user.uid)
    return {"deleted": True}
