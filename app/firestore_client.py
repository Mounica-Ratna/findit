"""Firebase Admin, Firestore, and Cloud Storage client helpers."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status

from app.config import ALLOWED_IMAGE_TYPES, Settings, get_settings

_firebase_app = None


def init_firebase_app(settings: Settings | None = None):
    """Initialize Firebase Admin SDK once from FIREBASE_SERVICE_ACCOUNT_JSON."""
    global _firebase_app
    if _firebase_app is not None:
        return _firebase_app

    import firebase_admin
    from firebase_admin import credentials

    if firebase_admin._apps:
        _firebase_app = firebase_admin.get_app()
        return _firebase_app

    cfg = settings or get_settings()
    if not cfg.firebase_service_account_json:
        return None

    try:
        cred_dict = json.loads(cfg.firebase_service_account_json)
    except json.JSONDecodeError as exc:
        raise RuntimeError("FIREBASE_SERVICE_ACCOUNT_JSON is not valid JSON.") from exc

    cred = credentials.Certificate(cred_dict)
    options: dict[str, Any] = {}
    if cfg.firebase_storage_bucket:
        options["storageBucket"] = cfg.firebase_storage_bucket
    _firebase_app = firebase_admin.initialize_app(cred, options or None)
    return _firebase_app


MEDIA_PREFIX = "/media/"
_MEDIA_PATH_RE = re.compile(r"^items/\d{8}/[0-9a-f]{32}\.(?:jpg|png|webp)$")


def _sort_key(value: Any) -> tuple[int, float, str]:
    """Sort numbers numerically and everything else as text (so 100 > 88, not "100" < "88")."""
    if isinstance(value, bool) or value is None:
        return (1, 0.0, str(value or ""))
    if isinstance(value, (int, float)):
        return (0, float(value), "")
    return (1, 0.0, str(value))


class InMemoryStore:
    """Lightweight in-memory store used only in tests when explicitly injected."""

    def __init__(self) -> None:
        self.collections: dict[str, dict[str, dict[str, Any]]] = {
            "users": {},
            "items": {},
            "private_details": {},
            "matches": {},
            "verifications": {},
            "handovers": {},
            "notifications": {},
            "agent_logs": {},
        }

    def get_doc(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        doc = self.collections.setdefault(collection, {}).get(doc_id)
        return dict(doc) if doc is not None else None

    def set_doc(self, collection: str, doc_id: str, data: dict[str, Any], merge: bool = False) -> None:
        col = self.collections.setdefault(collection, {})
        if merge and doc_id in col:
            updated = dict(col[doc_id])
            updated.update(data)
            col[doc_id] = updated
        else:
            col[doc_id] = dict(data)

    def delete_doc(self, collection: str, doc_id: str) -> None:
        self.collections.setdefault(collection, {}).pop(doc_id, None)

    def list_docs(
        self,
        collection: str,
        filters: list[tuple[str, str, Any]] | None = None,
        order_by: str | None = None,
        descending: bool = True,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        docs = [dict(d) for d in self.collections.setdefault(collection, {}).values()]
        if filters:
            for field_name, op, value in filters:
                if op == "==":
                    docs = [d for d in docs if d.get(field_name) == value]
                elif op == "in":
                    docs = [d for d in docs if d.get(field_name) in value]
        if order_by:
            docs.sort(key=lambda d: _sort_key(d.get(order_by)), reverse=descending)
        if limit is not None:
            docs = docs[:limit]
        return docs


class FirestoreStore:
    """Production Firestore data access wrapper (backend-only via Admin SDK)."""

    def __init__(self, client: Any) -> None:
        self.client = client

    def get_doc(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        snap = self.client.collection(collection).document(doc_id).get()
        if not snap.exists:
            return None
        data = snap.to_dict() or {}
        data.setdefault("id", snap.id)
        return data

    def set_doc(self, collection: str, doc_id: str, data: dict[str, Any], merge: bool = False) -> None:
        self.client.collection(collection).document(doc_id).set(data, merge=merge)

    def delete_doc(self, collection: str, doc_id: str) -> None:
        self.client.collection(collection).document(doc_id).delete()

    def list_docs(
        self,
        collection: str,
        filters: list[tuple[str, str, Any]] | None = None,
        order_by: str | None = None,
        descending: bool = True,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        query: Any = self.client.collection(collection)
        if filters:
            for field_name, op, value in filters:
                query = query.where(field_name, op, value)
        elif order_by:
            # Unfiltered queries can sort and limit inside Firestore (no composite index needed),
            # so we only read the documents we return.
            from google.cloud.firestore_v1 import Query

            direction = Query.DESCENDING if descending else Query.ASCENDING
            query = query.order_by(order_by, direction=direction)
            if limit is not None:
                query = query.limit(limit)
        results: list[dict[str, Any]] = []
        for snap in query.stream():
            data = snap.to_dict() or {}
            data.setdefault("id", snap.id)
            results.append(data)
        if order_by:
            results.sort(key=lambda d: _sort_key(d.get(order_by)), reverse=descending)
        if limit is not None:
            results = results[:limit]
        return results


def get_store(settings: Settings | None = None) -> FirestoreStore:
    """Return a FirestoreStore backed by Firebase Admin SDK."""
    cfg = settings or get_settings()
    app = init_firebase_app(cfg)
    if app is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Firebase Admin is not configured on the server.",
        )
    from firebase_admin import firestore

    return FirestoreStore(firestore.client(app=app))


def upload_photo_to_storage(
    data: bytes,
    content_type: str,
    filename: str,
    settings: Settings | None = None,
) -> str:
    """Validate and upload an item image to a private Cloud Storage bucket.

    Returns an app-relative URL (``/media/items/...``); the image is served by the backend,
    so the bucket never needs public access.
    """
    cfg = settings or get_settings()
    if content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported image type. Please upload JPEG, PNG, or WebP.",
        )
    if not data or len(data) > cfg.max_upload_bytes:
        max_mb = cfg.max_upload_bytes // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Image must be non-empty and under {max_mb} MB.",
        )

    app = init_firebase_app(cfg)
    if app is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Firebase Cloud Storage is not configured.",
        )

    from firebase_admin import storage

    ext = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
    }[content_type]
    blob_name = f"items/{datetime.now(timezone.utc).strftime('%Y%m%d')}/{uuid.uuid4().hex}{ext}"
    bucket = storage.bucket(app=app)
    blob = bucket.blob(blob_name)
    blob.upload_from_string(data, content_type=content_type)
    return f"{MEDIA_PREFIX}{blob_name}"


def is_valid_media_path(blob_name: str) -> bool:
    """Return True only for blob names this app itself generates (blocks path traversal)."""
    return bool(_MEDIA_PATH_RE.match(blob_name))


def load_media_bytes(photo_url: str, settings: Settings | None = None) -> tuple[bytes, str] | None:
    """Download an item photo stored by upload_photo_to_storage; None if not a stored photo."""
    if not photo_url or not photo_url.startswith(MEDIA_PREFIX):
        return None
    blob_name = photo_url[len(MEDIA_PREFIX):]
    if not is_valid_media_path(blob_name):
        return None
    app = init_firebase_app(settings or get_settings())
    if app is None:
        return None
    from firebase_admin import storage

    blob = storage.bucket(app=app).blob(blob_name)
    if not blob.exists():
        return None
    data = blob.download_as_bytes()
    mime = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[blob_name.rsplit(".", 1)[1]]
    return data, mime


def now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()
