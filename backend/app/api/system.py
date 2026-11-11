"""Session, health and settings. Nothing here ever returns a secret value."""
from __future__ import annotations

import logging
import subprocess
from threading import Event, Lock

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .. import audit
from ..config import get_settings
from ..db import get_db, get_engine, utcnow
from ..extraction.gemini_client import classify_error, SAFE_MESSAGES, _client
from ..extraction.ocr import tesseract_available
from ..extraction.service import record_gemini_outcome, reserve_gemini_call
from ..models import ApiUsage, ExtractionCache, Invoice, ProcessingRun, PurchaseOrder, Vendor
from ..security import (
    check_sign_in_rate,
    clear_session_cookie,
    create_session_cookie,
    password_matches,
    read_session,
    require_access,
    require_reviewer,
)

router = APIRouter(prefix="/api", tags=["system"])
logger = logging.getLogger("invoiceai.system")
_reset_lock = Lock()
seeding = Event()
seed_finished = Event()


class SignIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    password: str | None = None


@router.get("/auth/session")
def session_status(request: Request):
    name = read_session(request)
    return {"authenticated": name is not None, "name": name,
            "access_required": get_settings().access_control_enabled}


@router.post("/auth/session")
def sign_in(body: SignIn, request: Request, response: Response):
    check_sign_in_rate(request)
    if not password_matches(body.password):
        raise HTTPException(401, "That password is not correct.")
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Please enter your name.")
    create_session_cookie(response, name)
    return {"authenticated": True, "name": name}


@router.delete("/auth/session")
def sign_out(response: Response):
    clear_session_cookie(response)
    return {"authenticated": False}


@router.get("/health")
def health():
    return {"status": "ok", "time": utcnow().isoformat(), "seeding": seeding.is_set()}


@router.get("/health/deep")
def deep_health(response: Response):
    """Also proves the database answers. For an uptime monitor: its regular visits keep a
    free host awake and count as activity on a free database, so neither goes to sleep."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("select 1"))
        database = "ok"
    except Exception:
        logger.warning("deep_health_database_unreachable")
        database = "unreachable"
        response.status_code = 503
    return {"status": "ok" if database == "ok" else "degraded", "database": database,
            "seeding": seeding.is_set(), "time": utcnow().isoformat()}


@router.get("/health/ready")
def ready(response: Response):
    """Ready once demo data is in place. Used by the end-to-end tests."""
    done = seed_finished.is_set() or not get_settings().auto_seed
    response.status_code = 200 if done else 503
    return {"ready": done}


def _tesseract_version() -> str | None:
    path = get_settings().tesseract_path
    if path is None:
        return None
    try:
        output = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=5)
        return (output.stdout or output.stderr).splitlines()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        return None


def _database_status(db: Session) -> dict:
    engine = get_engine()
    try:
        db.execute(text("select 1"))
        connected = True
    except Exception:
        connected = False
    return {
        "connected": connected, "dialect": engine.dialect.name,
        "location": "Local file" if engine.dialect.name == "sqlite" else "Hosted PostgreSQL",
        "invoices": db.scalar(select(func.count()).select_from(Invoice)),
        "vendors": db.scalar(select(func.count()).select_from(Vendor)),
        "purchase_orders": db.scalar(select(func.count()).select_from(PurchaseOrder)),
        "cached_extractions": db.scalar(select(func.count()).select_from(ExtractionCache)),
    }


@router.get("/settings/status", dependencies=[Depends(require_access)])
def settings_status(db: Session = Depends(get_db)):
    settings = get_settings()
    today = db.get(ApiUsage, (utcnow().date(), "gemini"))
    history = list(db.scalars(select(ApiUsage).order_by(ApiUsage.day.desc()).limit(7)))
    state = "connected"
    if settings.llm_provider != "gemini":
        state = "disabled"
    elif not settings.gemini_configured:
        state = "not_configured"
    elif today and today.last_status not in (None, "ok"):
        state = "error"
    elif today is None or today.last_status is None:
        state = "configured"
    return {
        "application": {
            "mode": settings.app_mode,
            "name": "InvoiceAI",
            "demo_reset_allowed": settings.allow_demo_reset,
            "ephemeral": settings.app_mode == "hosted" and (
                settings.storage_backend == "local" or get_engine().dialect.name == "sqlite"
            ),
        },
        "ai": {
            "provider": "Google Gemini Developer API" if settings.llm_provider == "gemini" else "None",
            "model": settings.gemini_model,
            "backup_model": (settings.gemini_fallback_model or "").strip() or None,
            "key_configured": settings.gemini_configured,
            "state": state,
            "last_status": today.last_status if today else None,
            "last_status_message": SAFE_MESSAGES.get(today.last_status) if today and today.last_status else None,
            "tier": "Standard free tier, pinned on every request",
            "fallback": "Local parser, always labelled as local",
        },
        "usage": {
            "calls_today": today.calls if today else 0,
            "failures_today": today.failures if today else 0,
            "daily_limit": settings.max_gemini_calls_per_day,
            "per_minute_limit": settings.max_gemini_calls_per_minute,
            "last_call_at": today.last_call_at.isoformat() if today and today.last_call_at else None,
            "history": [{"day": row.day.isoformat(), "calls": row.calls, "failures": row.failures} for row in history],
            "note": "Local safety limits, not a statement of Google's actual quota. Every request to Google "
                    "is counted, including retries and connection tests. The count resets at midnight UTC.",
        },
        "database": _database_status(db),
        "storage": {"backend": settings.storage_backend,
                    "location": {"local": "Local disk", "database": "Inside the database",
                                 "supabase": "Private Supabase bucket"}[settings.storage_backend]},
        "ocr": {"available": tesseract_available(), "version": _tesseract_version()},
        "limits": {"max_upload_mb": settings.max_upload_mb, "max_pdf_pages": settings.max_pdf_pages,
                   "uploads_per_minute": settings.uploads_per_minute, "uploads_per_day": settings.uploads_per_day},
        "rules": {"default_tolerance_pct": str(settings.default_tolerance_pct),
                  "note": "A demonstration setting, not an industry standard. Each PO can set its own."},
        "security": {
            "access_control": settings.access_control_enabled,
            "secrets": "Held in server environment variables, never sent to the browser.",
            "audit": "Append-only, with a hash chain that detects later edits.",
            "privacy": "Invoices sent to the Gemini free tier may be used by Google to improve its "
                       "products, so use synthetic documents only.",
        },
    }


@router.post("/settings/test-ai")
def test_ai(request: Request):
    """Checks the key by fetching model details, which generates nothing. It still
    passes through the usage gate and is counted, so every request to Google shows."""
    require_reviewer(request)
    settings = get_settings()
    if not settings.gemini_configured:
        return {"ok": False, "message": "No Gemini API key is configured."}
    refusal = reserve_gemini_call(wait=False)
    if refusal is not None:
        return {"ok": False, "message": SAFE_MESSAGES[refusal]}
    # The client must be held in a variable. A temporary one is closed as soon as it is
    # no longer referenced, before its request has been sent.
    client = _client()
    try:
        model = client.models.get(model=settings.gemini_model)
    except Exception as error:
        kind = classify_error(error)
        record_gemini_outcome(kind)
        logger.warning("gemini_test_failed kind=%s", kind)
        return {"ok": False, "message": SAFE_MESSAGES.get(kind, SAFE_MESSAGES["unknown"])}
    record_gemini_outcome("ok")
    return {"ok": True, "message": f"Connected. {getattr(model, 'display_name', None) or settings.gemini_model} is available."}


@router.post("/admin/reset-demo")
def reset_demo(request: Request, db: Session = Depends(get_db)):
    """Rebuilds the demonstration database. This resets a demo environment, audit log
    included. It is not a way to edit history, and it can be disabled by configuration.
    The Gemini cache and usage counter survive, so a reset never resets the API limit."""
    reviewer = require_reviewer(request)
    if not get_settings().allow_demo_reset:
        raise HTTPException(403, "Resetting is disabled on this deployment.")
    active = db.scalar(select(func.count()).select_from(ProcessingRun).where(
        ProcessingRun.status.in_(("queued", "running"))))
    if active:
        raise HTTPException(409, "An invoice is still processing. Try again when it finishes.")
    db.close()
    if not _reset_lock.acquire(blocking=False):
        raise HTTPException(409, "A reset is already running.")
    try:
        from data_generation.seed_database import seed

        results = seed(reset=True)
    finally:
        _reset_lock.release()
    audit.record("demo.reset", f"{reviewer} reset the demonstration data.", actor=reviewer)
    return {"ok": True, "invoices": len(results)}
