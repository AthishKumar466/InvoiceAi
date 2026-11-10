"""Chooses how a document's fields are extracted, and reports which route was taken.

Order of preference: cached result, Gemini, local parser. Whatever happens the
caller gets a result plus an honest record of where it came from.
"""
from __future__ import annotations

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
from .gemini_client import GeminiFailure, extract_with_gemini, models_to_try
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


def _today() -> date:
    return utcnow().date()


LOCAL_LIMIT = "local_limit"
LOCAL_MINUTE_LIMIT = "local_minute_limit"


def reserve_gemini_call() -> str | None:
    """The single gate in front of every request to Google.

    Returns None when the call may go ahead, or the kind of limit that stopped it. The
    per-minute check runs first because it is held in memory and costs nothing. The daily
    allowance is then taken with one conditional UPDATE, so two simultaneous requests
    cannot both take the last call.
    """
    settings = get_settings()
    if not limiter.allow("gemini:minute", settings.max_gemini_calls_per_minute, 60):
        return LOCAL_MINUTE_LIMIT
    limit = settings.max_gemini_calls_per_day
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


def _local(content: DocumentContent, reason: str, kind: str) -> ExtractionOutcome:
    return ExtractionOutcome(
        data=parse_invoice(content), source="local", fallback_reason=reason, fallback_kind=kind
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
) -> ExtractionOutcome:
    if fixture is not None:
        return ExtractionOutcome(data=fixture(content), source="fixture")

    settings = get_settings()
    if not allow_ai:
        return _local(content, "AI extraction is disabled for this run.", "disabled")
    if settings.llm_provider != "gemini":
        return _local(content, "No AI provider is enabled.", "disabled")
    if not settings.gemini_configured:
        return _local(content, "No Gemini API key is configured.", "missing_key")

    if not force_refresh:
        for model in models_to_try():
            cached = _cached(session, sha256, model)
            if cached is not None:
                return ExtractionOutcome(data=cached, source="cache", model=model)

    use_pdf = content.method == "ocr" and (content.ocr_confidence or 0) < NATIVE_PDF_OCR_THRESHOLD
    try:
        result = extract_with_gemini(
            text=None if use_pdf else content.text,
            pdf_bytes=pdf_bytes if use_pdf else None,
            reserve_call=reserve_gemini_call,
            record_outcome=record_gemini_outcome,
        )
    except GeminiFailure as failure:
        return _local(content, str(failure), failure.kind)
    _store(session, sha256, result.model, result.data)
    return ExtractionOutcome(data=result.data, source="gemini", model=result.model, mode=result.mode)
