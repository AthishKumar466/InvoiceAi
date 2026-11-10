"""Append-only audit log with a hash chain.

Each entry stores the hash of the previous entry, so editing or removing any past
row breaks every hash after it, and verify_chain will show where. Entries are written
by their own short transaction, after the work they describe has committed.
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime
from typing import Any

from sqlalchemy import select

from .db import get_session_factory, utcnow
from .models import AuditEvent

_lock = threading.Lock()


def _digest(prev_hash: str, event_type: str, invoice_id: str | None, actor: str,
            summary: str, detail: Any, created_at: datetime) -> str:
    canonical = json.dumps(
        {"prev": prev_hash, "type": event_type, "invoice": invoice_id, "actor": actor,
         "summary": summary, "detail": detail, "at": created_at.isoformat()},
        sort_keys=True, default=str, separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def record(event_type: str, summary: str, *, invoice_id: str | None = None, actor: str = "system",
           detail: dict[str, Any] | None = None) -> None:
    with _lock:
        session = get_session_factory()()
        try:
            last = session.scalar(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(1))
            prev_hash = last.entry_hash if last else ""
            created_at = utcnow()
            session.add(AuditEvent(
                invoice_id=invoice_id, event_type=event_type, actor=actor, summary=summary, detail=detail,
                prev_hash=prev_hash, created_at=created_at,
                entry_hash=_digest(prev_hash, event_type, invoice_id, actor, summary, detail, created_at),
            ))
            session.commit()
        finally:
            session.close()


def verify_chain() -> dict[str, Any]:
    session = get_session_factory()()
    try:
        previous, count = "", 0
        for event in session.scalars(select(AuditEvent).order_by(AuditEvent.id)):
            expected = _digest(previous, event.event_type, event.invoice_id, event.actor, event.summary,
                               event.detail, event.created_at)
            if event.prev_hash != previous or event.entry_hash != expected:
                return {"valid": False, "entries": count, "broken_at": event.id}
            previous = event.entry_hash
            count += 1
        return {"valid": True, "entries": count, "broken_at": None}
    finally:
        session.close()
