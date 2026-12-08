"""HTML page routes serving Jinja2 templates."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.config import BASE_DIR, CAMPUS_BUILDINGS, HANDOVER_TIME_SLOTS, ITEM_CATEGORIES

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

router = APIRouter(tags=["pages"])


def _render(request: Request, name: str, active_nav: str = "", **extra) -> HTMLResponse:
    """Render a template using Starlette's current TemplateResponse(request, name, context) signature."""
    context = {
        "active_nav": active_nav,
        "buildings": CAMPUS_BUILDINGS,
        "categories": ITEM_CATEGORIES,
        "time_slots": HANDOVER_TIME_SLOTS,
        **extra,
    }
    return templates.TemplateResponse(request, name, context)


@router.get("/", response_class=HTMLResponse)
@router.get("/home", response_class=HTMLResponse)
def home_page(request: Request) -> HTMLResponse:
    return _render(request, "home.html", active_nav="home")


@router.get("/signin", response_class=HTMLResponse)
def signin_page(request: Request) -> HTMLResponse:
    return _render(request, "signin.html")


@router.get("/forgot-password", response_class=HTMLResponse)
def forgot_password_page(request: Request) -> HTMLResponse:
    return _render(request, "forgot_password.html")


@router.get("/profile", response_class=HTMLResponse)
def profile_page(request: Request) -> HTMLResponse:
    return _render(request, "profile.html", active_nav="profile")


@router.get("/report-lost", response_class=HTMLResponse)
def report_lost_page(request: Request) -> HTMLResponse:
    return _render(request, "report_lost.html", active_nav="lost")


@router.get("/report-found", response_class=HTMLResponse)
def report_found_page(request: Request) -> HTMLResponse:
    return _render(request, "report_found.html", active_nav="found")


@router.get("/matches", response_class=HTMLResponse)
def matches_page(request: Request) -> HTMLResponse:
    return _render(request, "matches.html", active_nav="matches")


@router.get("/verify/{match_id}", response_class=HTMLResponse)
def verify_page(request: Request, match_id: str) -> HTMLResponse:
    return _render(request, "verify.html", active_nav="matches", match_id=match_id)


@router.get("/handover/{match_id}", response_class=HTMLResponse)
def handover_page(request: Request, match_id: str) -> HTMLResponse:
    return _render(request, "handover.html", active_nav="matches", match_id=match_id)


@router.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request) -> HTMLResponse:
    return _render(request, "admin.html", active_nav="admin")


@router.get("/states", response_class=HTMLResponse)
def states_page(request: Request) -> HTMLResponse:
    return _render(request, "states.html")
