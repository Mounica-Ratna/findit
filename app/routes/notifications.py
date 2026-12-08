"""In-app notifications routes for the header bell/inbox."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import AuthenticatedUser, get_current_user, get_db
from app.rate_limit import rate_limit

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("", dependencies=[Depends(rate_limit)])
def list_notifications(
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return notifications for the signed-in user."""
    items = db.list_docs(
        "notifications",
        filters=[("user_uid", "==", user.uid)],
        order_by="created_at",
        descending=True,
        limit=20,
    )
    unread_count = sum(1 for n in items if not n.get("read"))
    return {"notifications": items, "unread_count": unread_count}


@router.post("/{notif_id}/read", dependencies=[Depends(rate_limit)])
def mark_notification_read(
    notif_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Mark a notification as read."""
    notif = db.get_doc("notifications", notif_id)
    if not notif:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    if notif.get("user_uid") != user.uid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    db.set_doc("notifications", notif_id, {"read": True}, merge=True)
    return {"ok": True}
