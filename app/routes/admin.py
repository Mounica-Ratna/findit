"""Admin dashboard and report management routes (admin role required)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import AuthenticatedUser, get_db, require_admin
from app.rate_limit import rate_limit
from app.schemas import AdminReportUpdate

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/dashboard", dependencies=[Depends(rate_limit)])
def get_admin_dashboard(
    admin: AuthenticatedUser = Depends(require_admin),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return all reports (without private_details), recovery metrics, and agent activity logs."""
    items = db.list_docs("items", order_by="created_at", descending=True, limit=100)
    logs = db.list_docs("agent_logs", order_by="created_at", descending=True, limit=25)

    total = len(items)
    collected = sum(1 for i in items if i.get("status") == "collected")
    recovery_rate = round((collected / total) * 100, 1) if total else 0.0

    return {
        "admin": {"uid": admin.uid, "email": admin.email},
        "metrics": {
            "total_reports": total,
            "collected_count": collected,
            "recovery_rate": recovery_rate,
        },
        "reports": items,
        "agent_logs": logs,
    }


@router.patch("/reports/{item_id}", dependencies=[Depends(rate_limit)])
def update_report_status(
    item_id: str,
    payload: AdminReportUpdate,
    admin: AuthenticatedUser = Depends(require_admin),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Allow an admin to update an item's status (e.g. mark collected)."""
    item = db.get_doc("items", item_id)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
    db.set_doc("items", item_id, {"status": payload.status}, merge=True)
    return {"id": item_id, "status": payload.status, "updated_by": admin.uid}
