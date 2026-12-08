"""Serves item photos from the private Cloud Storage bucket through the backend."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import Response

from app.firestore_client import MEDIA_PREFIX, is_valid_media_path, load_media_bytes

router = APIRouter(tags=["media"])


@router.get("/media/{blob_path:path}")
def get_media(blob_path: str, request: Request) -> Response:
    """Return an item photo. Only app-generated blob names are accepted (no path traversal)."""
    if not is_valid_media_path(blob_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found.")
    loader = getattr(request.app.state, "media_loader", None) or load_media_bytes
    try:
        found = loader(f"{MEDIA_PREFIX}{blob_path}")
    except Exception:  # noqa: BLE001 - storage outage shows the placeholder instead of a 500
        found = None
    if found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found.")
    data, mime = found
    return Response(
        content=data,
        media_type=mime,
        headers={
            "Cache-Control": "public, max-age=86400, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )
