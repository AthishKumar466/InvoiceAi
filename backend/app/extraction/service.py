"""Chooses how a document's fields are extracted, and reports which route was taken.

Order of preference: cached result, Gemini, local parser. Whatever happens the
caller gets a result plus an honest record of where it came from.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_session_factory, utcnow
from ..models import ApiUsage, ExtractionCache
from ..security import limiter
from .document import DocumentContent
from .gemini_client import SAFE_MESSAGES, GeminiFailure, Progress, extract_with_gemini, models_to_try
from .local_parser import parse_invoice
from .schema import ExtractedInvoice

PROVIDER = "gemini"
# Below this mean OCR confidence the text is too poor to send, so Gemini reads the PDF.
NATIVE_PDF_OCR_THRESHOLD = 60.0

FixtureExtractor = Callable[[DocumentContent], ExtractedInvoice]


@dataclass
class ExtractionOutcome:
    data: ExtractedInvoice
    source: str
    model: str | None = None
    mode: str | None = None
    fallback_reason: str | None = None
    fallback_kind: str | None = None
    notes: list[str] = field(default_factory=list)
    # Every request made to Google for this document: model, role, outcome, milliseconds.
    attempts: list[dict] = field(default_factory=list)


def _today() -> date:
    return utcnow().date()


LOCAL_LIMIT = "local_limit"
LOCAL_MINUTE_LIMIT = "local_minute_limit"
MINUTE_KEY = "gemini:minute"
MINUTE_WINDOW = 60

Waiting = Callable[[float], None]


def _daily_exhausted(limit: int) -> bool:
    session = get_session_factory()()
    try:
        usage = session.get(ApiUsage, (_today(), PROVIDER))
        return usage is not None and usage.calls >= limit
    finally:
        session.close()


def reserve_gemini_call(on_wait: Waiting | None = None, *, wait: bool = True) -> str | None:
    """The single gate in front of every request to Google.

    Returns None when the call may go ahead, or the kind of limit that stopped it.

    The per-minute limit queues: a document waits for the next free slot, up to
    GEMINI_QUEUE_WAIT_SECONDS, so a batch of uploads is read by Gemini instead of
    spilling over to the local parser. on_wait is told how long each wait will be.
    The daily limit never waits. Its allowance is taken with one conditional UPDATE, so
    two simultaneous requests cannot both take the last call.
    """
    settings = get_settings()
    limit = settings.max_gemini_calls_per_day
    if _daily_exhausted(limit):
        return LOCAL_LIMIT
    per_minute = settings.max_gemini_calls_per_minute
    deadline = time.monotonic() + (max(0, settings.gemini_queue_wait_seconds) if wait else 0)
    while not limiter.allow(MINUTE_KEY, per_minute, MINUTE_WINDOW):
        pause = limiter.retry_after(MINUTE_KEY, per_minute, MINUTE_WINDOW) + 0.05
        if time.monotonic() + pause > deadline:
            return LOCAL_MINUTE_LIMIT
        if on_wait is not None:
            on_wait(pause)
        time.sleep(pause)
    session = get_session_factory()()
    try:
        today = _today()
        if session.get(ApiUsage, (today, PROVIDER)) is None:
            session.add(ApiUsage(day=today, provider=PROVIDER, calls=0, failures=0))
            try:
                session.commit()
            except Exception:
                session.rollback()
        result = session.execute(
            update(ApiUsage)
            .where(ApiUsage.day == today, ApiUsage.provider == PROVIDER, ApiUsage.calls < limit)
            .values(calls=ApiUsage.calls + 1, last_call_at=utcnow())
        )
        session.commit()
        return None if result.rowcount == 1 else LOCAL_LIMIT
    finally:
        session.close()


def record_gemini_outcome(status: str) -> None:
    session = get_session_factory()()
    try:
        values = {"last_status": status}
        if status != "ok":
            values["failures"] = ApiUsage.failures + 1
        session.execute(
            update(ApiUsage)
            .where(ApiUsage.day == _today(), ApiUsage.provider == PROVIDER)
            .values(**values)
        )
        session.commit()
    finally:
        session.close()


def _cached(session: Session, sha256: str, model: str) -> ExtractedInvoice | None:
    row = session.scalar(
        select(ExtractionCache).where(
            ExtractionCache.file_sha256 == sha256,
            ExtractionCache.provider == PROVIDER,
            ExtractionCache.model == model,
        )
    )
    return ExtractedInvoice.model_validate(row.payload) if row else None


def _store(session: Session, sha256: str, model: str, data: ExtractedInvoice) -> None:
    payload = data.model_dump(mode="json")
    row = session.scalar(
        select(ExtractionCache).where(
            ExtractionCache.file_sha256 == sha256,
            ExtractionCache.provider == PROVIDER,
            ExtractionCache.model == model,
        )
    )
    if row:
        row.payload = payload
    else:
        session.add(ExtractionCache(file_sha256=sha256, provider=PROVIDER, model=model, payload=payload))
    session.commit()


def _local(content: DocumentContent, reason: str, kind: str, attempts: list[dict] | None = None,
           report: Progress | None = None) -> ExtractionOutcome:
    if report is not None:
        report(f"Reading the fields with the local parser. {reason}", {"kind": "local", "reason": kind})
    return ExtractionOutcome(
        data=parse_invoice(content), source="local", fallback_reason=reason, fallback_kind=kind,
        attempts=attempts or [],
    )


def extract_fields(
    session: Session,
    *,
    sha256: str,
    content: DocumentContent,
    pdf_bytes: bytes,
    allow_ai: bool = True,
    force_refresh: bool = False,
    fixture: FixtureExtractor | None = None,
    on_progress: Progress | None = None,
) -> ExtractionOutcome:
    """on_progress receives each step as it happens, for the live view."""
    if fixture is not None:
        return ExtractionOutcome(data=fixture(content), source="fixture")

    settings = get_settings()
    if not allow_ai:
        return _local(content, "AI extraction is disabled for this run.", "disabled", report=on_progress)
    if settings.llm_provider != "gemini":
        return _local(content, "No AI provider is enabled.", "disabled", report=on_progress)
    if not settings.gemini_configured:
        return _local(content, "No Gemini API key is configured.", "missing_key", report=on_progress)

    if not force_refresh:
        for model in models_to_try():
            cached = _cached(session, sha256, model)
            if cached is not None:
                if on_progress is not None:
                    on_progress(f"This exact file was read before by {model}. Reusing that result, so no API call "
                                "is made.", {"kind": "cache", "model": model})
                return ExtractionOutcome(data=cached, source="cache", model=model)

    def waiting(seconds: float) -> None:
        if on_progress is not None:
            on_progress(
                f"Waiting for AI capacity: the limit is {settings.max_gemini_calls_per_minute} calls a minute. "
                f"Next slot in {seconds:.0f}s.",
                {"kind": "queue", "seconds": round(seconds, 1), "limit": settings.max_gemini_calls_per_minute},
            )

    use_pdf = content.method == "ocr" and (content.ocr_confidence or 0) < NATIVE_PDF_OCR_THRESHOLD
    try:
        result = extract_with_gemini(
            text=None if use_pdf else content.text,
            pdf_bytes=pdf_bytes if use_pdf else None,
            reserve_call=lambda: reserve_gemini_call(waiting),
            record_outcome=record_gemini_outcome,
            on_progress=on_progress,
        )
    except GeminiFailure as failure:
        return _local(content, SAFE_MESSAGES.get(failure.kind, str(failure)), failure.kind, failure.attempts, on_progress)
    _store(session, sha256, result.model, result.data)
    return ExtractionOutcome(data=result.data, source="gemini", model=result.model, mode=result.mode,
                             attempts=result.log)
