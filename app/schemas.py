"""Pydantic request and response schemas for all FindIt API endpoints."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.config import CAMPUS_BUILDINGS, ITEM_CATEGORIES

# Item photos must be ones this app uploaded (/media/...) or the bundled placeholder,
# so users cannot inject external tracking URLs or javascript: links into the feed.
_ALLOWED_PHOTO_PREFIXES = ("/media/items/", "/static/img/")


def _validate_photo_url(v: str) -> str:
    v = v.strip()
    if v and not v.startswith(_ALLOWED_PHOTO_PREFIXES):
        raise ValueError("photo_url must be a photo uploaded through FindIt.")
    if ".." in v:
        raise ValueError("Invalid photo_url.")
    return v


class LostItemCreate(BaseModel):
    """Payload for reporting a lost item."""

    category: str = Field(..., min_length=2, max_length=40)
    description: str = Field(..., min_length=5, max_length=1000)
    location_building: str = Field(..., min_length=2, max_length=100)
    location_detail: str = Field(default="", max_length=200)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    occurred_at: str = Field(..., min_length=4, max_length=64)
    private_clues: str = Field(..., min_length=3, max_length=1000)
    photo_url: str = Field(default="", max_length=1000)

    @field_validator("photo_url")
    @classmethod
    def validate_photo_url(cls, v: str) -> str:
        return _validate_photo_url(v)

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        if v not in ITEM_CATEGORIES:
            raise ValueError(f"Category must be one of: {', '.join(ITEM_CATEGORIES)}")
        return v

    @field_validator("location_building")
    @classmethod
    def validate_building(cls, v: str) -> str:
        if v not in CAMPUS_BUILDINGS:
            raise ValueError(f"Building must be one of: {', '.join(CAMPUS_BUILDINGS)}")
        return v


class FoundItemCreate(BaseModel):
    """Payload for reporting a found item (finder supplies hidden details for verification)."""

    category: str = Field(..., min_length=2, max_length=40)
    description: str = Field(default="", max_length=1000)
    color: str = Field(default="", max_length=80)
    brand: str = Field(default="", max_length=100)
    visible_text: str = Field(default="", max_length=200)
    location_building: str = Field(..., min_length=2, max_length=100)
    location_detail: str = Field(default="", max_length=200)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    occurred_at: str = Field(..., min_length=4, max_length=64)
    storage_location: Literal["with_me", "security_desk"] = "security_desk"
    hidden_details: str = Field(..., min_length=3, max_length=1000)
    photo_url: str = Field(default="", max_length=1000)

    @field_validator("photo_url")
    @classmethod
    def validate_photo_url(cls, v: str) -> str:
        return _validate_photo_url(v)

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        if v not in ITEM_CATEGORIES:
            raise ValueError(f"Category must be one of: {', '.join(ITEM_CATEGORIES)}")
        return v

    @field_validator("location_building")
    @classmethod
    def validate_building(cls, v: str) -> str:
        if v not in CAMPUS_BUILDINGS:
            raise ValueError(f"Building must be one of: {', '.join(CAMPUS_BUILDINGS)}")
        return v


class ProfileUpdate(BaseModel):
    """Payload for updating user profile preferences."""

    email_notifications: bool


class VerifyAnswersRequest(BaseModel):
    """Payload for submitting 3 ownership verification answers."""

    answers: list[str] = Field(..., min_length=3, max_length=3)

    @field_validator("answers")
    @classmethod
    def validate_non_empty(cls, v: list[str]) -> list[str]:
        cleaned = [a.strip() for a in v]
        if any(not a for a in cleaned):
            raise ValueError("All 3 verification answers are required.")
        return cleaned


class HandoverScheduleRequest(BaseModel):
    """Payload for scheduling an item pickup after verification."""

    pickup_location: str = Field(..., min_length=2, max_length=120)
    time_slot: str = Field(..., min_length=2, max_length=60)


class AdminReportUpdate(BaseModel):
    """Payload for admin report status updates."""

    status: Literal["open", "suggested", "verifying", "verified", "handover_scheduled", "collected", "closed"]
