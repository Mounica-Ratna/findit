"""Firebase Authentication and role-based access dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings
from app.firestore_client import get_store, init_firebase_app, now_iso

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified user identity extracted from a Firebase ID token."""

    uid: str
    email: str
    display_name: str
    photo_url: str
    role: str


def verify_firebase_token(id_token: str, settings: Settings) -> dict[str, Any]:
    """Verify a Firebase ID token using Firebase Admin SDK."""
    app = init_firebase_app(settings)
    if app is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication service is not configured.",
        )
    from firebase_admin import auth as fb_auth

    try:
        return fb_auth.verify_id_token(id_token, app=app)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        ) from exc


def get_db(request: Request) -> Any:
    """Dependency returning the configured Firestore store (or test override)."""
    override = getattr(request.app.state, "store", None)
    if override is not None:
        return override
    return get_store()


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Any = Depends(get_db),
) -> AuthenticatedUser:
    """Require a valid Firebase ID token and return the synced user profile."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token.",
        )

    settings = get_settings()
    token_verifier = getattr(request.app.state, "token_verifier", None)
    if token_verifier is not None:
        decoded = token_verifier(credentials.credentials)
    else:
        decoded = verify_firebase_token(credentials.credentials, settings)

    uid = decoded.get("uid") or decoded.get("sub")
    if not uid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token payload.",
        )

    email = (decoded.get("email") or "").strip().lower()
    display_name = (decoded.get("name") or email.split("@")[0] or "FindIt User").strip()
    photo_url = (decoded.get("picture") or "").strip()

    existing = db.get_doc("users", uid)
    is_admin_email = email in settings.admin_emails
    role = "admin" if is_admin_email else (existing.get("role", "student") if existing else "student")

    if existing is None:
        db.set_doc(
            "users",
            uid,
            {
                "uid": uid,
                "email": email,
                "display_name": display_name,
                "photo_url": photo_url,
                "role": role,
                "email_notifications": True,
                "created_at": now_iso(),
            },
        )
    else:
        updates: dict[str, Any] = {}
        if existing.get("role") != role and is_admin_email:
            updates["role"] = "admin"
        if display_name and not existing.get("display_name"):
            updates["display_name"] = display_name
        if photo_url and existing.get("photo_url") != photo_url:
            updates["photo_url"] = photo_url
        if updates:
            db.set_doc("users", uid, updates, merge=True)

    return AuthenticatedUser(
        uid=uid,
        email=email,
        display_name=display_name,
        photo_url=photo_url,
        role=role,
    )


def require_admin(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    """Ensure the authenticated user has the admin role."""
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required.",
        )
    return user
