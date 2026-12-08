"""NotificationAgent: creates in-app notifications in Firestore."""

from __future__ import annotations

import uuid
from typing import Any

from app.firestore_client import now_iso


class NotificationAgent:
    """Stores in-app notifications in the Firestore `notifications` collection."""

    def notify(
        self,
        db: Any,
        user_uid: str,
        title: str,
        body: str,
        link: str = "/matches",
    ) -> dict[str, Any]:
        notif_id = uuid.uuid4().hex
        doc = {
            "id": notif_id,
            "user_uid": user_uid,
            "title": title,
            "body": body,
            "link": link,
            "read": False,
            "created_at": now_iso(),
        }
        db.set_doc("notifications", notif_id, doc)
        return doc
