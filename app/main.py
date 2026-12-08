"""Main FastAPI application for FindIt."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import BASE_DIR, get_settings
from app.routes import admin, handover, items, matches, media, notifications, pages, profile, verification

app = FastAPI(title="FindIt", version="1.0.0")

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app.include_router(pages.router)
app.include_router(items.router)
app.include_router(matches.router)
app.include_router(verification.router)
app.include_router(handover.router)
app.include_router(notifications.router)
app.include_router(profile.router)
app.include_router(admin.router)
app.include_router(media.router)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok"}


@app.get("/api/config")
def get_public_config() -> dict[str, object]:
    """Return public Firebase web configuration and Maps availability."""
    return get_settings().public_firebase_config()


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Return JSON for /api/* errors and styled HTML for browser page 404/403."""
    if request.url.path.startswith("/api/"):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    if exc.status_code in (403, 404):
        return templates.TemplateResponse(
            request,
            "states.html",
            {"active_nav": "", "error_code": exc.status_code},
            status_code=exc.status_code,
        )
    return HTMLResponse(content=str(exc.detail), status_code=exc.status_code)
