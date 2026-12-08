"""Ownership verification routes powered by VerificationAgent."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status

from app.agents.notification_agent import NotificationAgent
from app.agents.verification_agent import PHOTO_PASS_CONFIDENCE, VerificationAgent
from app.auth import AuthenticatedUser, get_current_user, get_db
from app.config import ALLOWED_IMAGE_TYPES, get_settings
from app.firestore_client import load_media_bytes, now_iso
from app.rate_limit import rate_limit
from app.schemas import VerifyAnswersRequest

router = APIRouter(prefix="/api/verify", tags=["verification"])
logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
MAX_PHOTO_CHECKS = 3
AI_BUSY_DETAIL = "The verification assistant is busy right now. Please try again in a minute."


def _get_verifier(request: Request) -> VerificationAgent:
    return getattr(request.app.state, "verification_agent", None) or VerificationAgent()


def _load_claim(db: Any, match_id: str, user: AuthenticatedUser) -> dict[str, Any]:
    """Return the match if the signed-in user is the lost item's owner, else 404/403."""
    match = db.get_doc("matches", match_id)
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")
    if match.get("lost_owner_uid") != user.uid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not own this claim.")
    return match


def _log(db: Any, action: str, summary: str) -> None:
    log_id = uuid.uuid4().hex
    db.set_doc(
        "agent_logs",
        log_id,
        {
            "id": log_id,
            "agent_name": "VerificationAgent",
            "action": action,
            "summary": summary,
            "created_at": now_iso(),
        },
    )


@router.get("/{match_id}", dependencies=[Depends(rate_limit)])
def get_verification_questions(
    match_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return 3 VerificationAgent questions generated from the found item's hidden details."""
    match = _load_claim(db, match_id, user)

    found_item = db.get_doc("items", match["found_item_id"]) or {}
    found_private = db.get_doc("private_details", match["found_item_id"]) or {}
    hidden_details = found_private.get("clues", "")

    verif = db.get_doc("verifications", match_id)
    if verif is None:
        try:
            questions = _get_verifier(request).generate_questions(found_item, hidden_details)
        except Exception as exc:  # noqa: BLE001 - nothing is saved, so the user can simply retry
            logger.exception("VerificationAgent failed to generate questions for %s.", match_id)
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=AI_BUSY_DETAIL) from exc
        verif = {
            "match_id": match_id,
            "owner_uid": user.uid,
            "questions": questions,
            "attempts_used": 0,
            "max_attempts": MAX_ATTEMPTS,
            "passed": False,
            "feedback": "",
            "photo_checks_used": 0,
            "updated_at": now_iso(),
        }
        db.set_doc("verifications", match_id, verif)
        if match.get("status") == "suggested":
            db.set_doc("matches", match_id, {"status": "verifying"}, merge=True)

    attempts_used = int(verif.get("attempts_used", 0))
    max_attempts = int(verif.get("max_attempts", MAX_ATTEMPTS))
    return {
        "match_id": match_id,
        "item_title": found_item.get("description") or found_item.get("category", "Found item"),
        "questions": verif["questions"],
        "attempts_used": attempts_used,
        "max_attempts": max_attempts,
        "attempts_remaining": max(0, max_attempts - attempts_used),
        "passed": bool(verif.get("passed", False)),
        "feedback": verif.get("feedback", ""),
        "proof_photo_checked": "photo_match" in verif,
        "status": "verified" if verif.get("passed") else ("failed" if attempts_used >= max_attempts else "verifying"),
    }


@router.post("/{match_id}/proof-photo", dependencies=[Depends(rate_limit)])
async def submit_proof_photo(
    match_id: str,
    request: Request,
    proof_photo: UploadFile = File(...),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Optional: compare a claimant's proof photo with the found item using Gemini vision.

    The image is analysed in memory and never stored; only the result is saved.
    """
    match = _load_claim(db, match_id, user)
    verif = db.get_doc("verifications", match_id)
    if not verif:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Load verification questions first.")
    if verif.get("passed"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Ownership is already verified.")
    if int(verif.get("attempts_used", 0)) >= int(verif.get("max_attempts", MAX_ATTEMPTS)):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No verification attempts remaining.")
    photo_checks = int(verif.get("photo_checks_used", 0))
    if photo_checks >= MAX_PHOTO_CHECKS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Proof photo limit reached.")

    settings = get_settings()
    if proof_photo.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported image type. Please upload JPEG, PNG, or WebP.",
        )
    data = await proof_photo.read(settings.max_upload_bytes + 1)
    if not data or len(data) > settings.max_upload_bytes:
        max_mb = settings.max_upload_bytes // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Image must be non-empty and under {max_mb} MB.",
        )

    found_item = db.get_doc("items", match["found_item_id"]) or {}
    loader = getattr(request.app.state, "media_loader", None) or load_media_bytes
    try:
        found_photo = loader(found_item.get("photo_url", ""))
    except Exception:  # noqa: BLE001 - comparison still works from the description alone
        logger.exception("Could not load found item photo for %s.", match_id)
        found_photo = None

    try:
        result = _get_verifier(request).compare_proof_photo(
            found_item, data, proof_photo.content_type, found_photo=found_photo
        )
    except Exception as exc:  # noqa: BLE001 - does not count as a photo check
        logger.exception("VerificationAgent proof photo check failed for %s.", match_id)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=AI_BUSY_DETAIL) from exc

    db.set_doc(
        "verifications",
        match_id,
        {
            "photo_match": bool(result["photo_match"]),
            "photo_confidence": int(result["confidence"]),
            "photo_checks_used": photo_checks + 1,
            "updated_at": now_iso(),
        },
        merge=True,
    )
    _log(
        db,
        "proof_photo_check",
        f"Match {match_id}: proof photo match={result['photo_match']} confidence={result['confidence']}.",
    )
    return {
        "match_id": match_id,
        "photo_match": bool(result["photo_match"]),
        "confidence": int(result["confidence"]),
        "note": result.get("note", ""),
        "photo_checks_remaining": MAX_PHOTO_CHECKS - photo_checks - 1,
    }


@router.post("/{match_id}", dependencies=[Depends(rate_limit)])
def submit_verification_answers(
    match_id: str,
    payload: VerifyAnswersRequest,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Grade the claimant's 3 answers (plus any proof photo result) without returning hidden details."""
    match = _load_claim(db, match_id, user)

    verif = db.get_doc("verifications", match_id)
    if not verif:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Load verification questions first.")

    attempts_used = int(verif.get("attempts_used", 0))
    max_attempts = int(verif.get("max_attempts", MAX_ATTEMPTS))

    if verif.get("passed"):
        return {
            "match_id": match_id,
            "passed": True,
            "attempts_used": attempts_used,
            "max_attempts": max_attempts,
            "attempts_remaining": max(0, max_attempts - attempts_used),
            "feedback": "Ownership already verified.",
            "status": "verified",
        }

    if attempts_used >= max_attempts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maximum verification attempts reached. Please contact Campus Security.",
        )

    found_private = db.get_doc("private_details", match["found_item_id"]) or {}
    lost_private = db.get_doc("private_details", match["lost_item_id"]) or {}

    try:
        result = _get_verifier(request).grade_answers(
            questions=verif["questions"],
            claimant_answers=payload.answers,
            found_hidden_details=found_private.get("clues", ""),
            lost_private_clues=lost_private.get("clues", ""),
        )
    except Exception as exc:  # noqa: BLE001 - an AI outage must not use up an attempt
        logger.exception("VerificationAgent failed to grade answers for %s.", match_id)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=AI_BUSY_DETAIL) from exc

    # Answers decide by default (2 of 3). A strong proof-photo match can make up for one missed answer.
    strong_photo = bool(verif.get("photo_match")) and int(verif.get("photo_confidence", 0)) >= PHOTO_PASS_CONFIDENCE
    correct_count = int(result.get("correct_count", 0))
    passed = bool(result["passed"]) or (strong_photo and correct_count >= 1)
    feedback = result.get("feedback", "")
    if passed and not result["passed"]:
        feedback = "Your answers plus your proof photo confirmed ownership."

    attempts_used += 1
    new_status = "verified" if passed else ("failed" if attempts_used >= max_attempts else "verifying")

    db.set_doc(
        "verifications",
        match_id,
        {
            "attempts_used": attempts_used,
            "passed": passed,
            "feedback": feedback,
            "updated_at": now_iso(),
        },
        merge=True,
    )
    db.set_doc("matches", match_id, {"status": new_status}, merge=True)
    _log(
        db,
        "verify_attempt",
        f"Match {match_id}: attempt {attempts_used}/{max_attempts} -> {new_status}"
        f"{' (proof photo helped)' if passed and not result['passed'] else ''}.",
    )

    if passed:
        NotificationAgent().notify(
            db,
            user_uid=user.uid,
            title="Ownership verified",
            body="Your ownership check passed. Schedule your pickup slot now.",
            link=f"/handover/{match_id}",
        )

    return {
        "match_id": match_id,
        "passed": passed,
        "attempts_used": attempts_used,
        "max_attempts": max_attempts,
        "attempts_remaining": max(0, max_attempts - attempts_used),
        "feedback": feedback,
        "status": new_status,
    }
