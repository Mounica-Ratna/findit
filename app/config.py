"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

CAMPUS_BUILDINGS: list[str] = [
    "Main Library",
    "Science Hall",
    "Student Union",
    "Engineering Hall",
    "North Dining Commons",
    "Recreation Center",
    "Arts & Humanities Building",
    "Campus Security Desk",
]

ITEM_CATEGORIES: list[str] = [
    "Bag",
    "Electronics",
    "Keys",
    "Wallet / ID",
    "Clothing",
    "Water Bottle",
    "Books / Notes",
    "Other",
]

HANDOVER_TIME_SLOTS: list[dict[str, str]] = [
    {"id": "today-1700", "label": "Today · 5:00 PM – 5:30 PM"},
    {"id": "today-1800", "label": "Today · 6:00 PM – 6:30 PM"},
    {"id": "tomorrow-0900", "label": "Tomorrow · 9:00 AM – 9:30 AM"},
    {"id": "tomorrow-1200", "label": "Tomorrow · 12:00 PM – 12:30 PM"},
]

ALLOWED_IMAGE_TYPES: set[str] = {"image/jpeg", "image/png", "image/webp"}


@dataclass(frozen=True)
class Settings:
    """Runtime settings read from environment variables."""

    app_env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    firebase_service_account_json: str = field(
        default_factory=lambda: os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
    )
    admin_emails: frozenset[str] = field(
        default_factory=lambda: frozenset(
            e.strip().lower()
            for e in os.getenv("ADMIN_EMAILS", "").split(",")
            if e.strip()
        )
    )
    firebase_api_key: str = field(default_factory=lambda: os.getenv("FIREBASE_API_KEY", "").strip())
    firebase_auth_domain: str = field(default_factory=lambda: os.getenv("FIREBASE_AUTH_DOMAIN", "").strip())
    firebase_project_id: str = field(default_factory=lambda: os.getenv("FIREBASE_PROJECT_ID", "").strip())
    firebase_storage_bucket: str = field(default_factory=lambda: os.getenv("FIREBASE_STORAGE_BUCKET", "").strip())
    firebase_messaging_sender_id: str = field(
        default_factory=lambda: os.getenv("FIREBASE_MESSAGING_SENDER_ID", "").strip()
    )
    firebase_app_id: str = field(default_factory=lambda: os.getenv("FIREBASE_APP_ID", "").strip())
    google_maps_api_key: str = field(default_factory=lambda: os.getenv("GOOGLE_MAPS_API_KEY", "").strip())
    max_upload_bytes: int = field(
        default_factory=lambda: int(os.getenv("MAX_UPLOAD_MB", "5")) * 1024 * 1024
    )
    rate_limit_per_minute: int = field(
        default_factory=lambda: int(os.getenv("RATE_LIMIT_PER_MINUTE", "60"))
    )

    def public_firebase_config(self) -> dict[str, object]:
        """Return public browser-safe Firebase web configuration."""
        return {
            "apiKey": self.firebase_api_key,
            "authDomain": self.firebase_auth_domain,
            "projectId": self.firebase_project_id,
            "storageBucket": self.firebase_storage_bucket,
            "messagingSenderId": self.firebase_messaging_sender_id,
            "appId": self.firebase_app_id,
            "mapsEnabled": bool(self.google_maps_api_key),
            "googleMapsApiKey": self.google_maps_api_key,
        }


def get_settings() -> Settings:
    """Construct a Settings instance from the current environment."""
    return Settings()
