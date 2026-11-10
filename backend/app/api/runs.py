"""Live processing. The stream is a tail of stored events, so a client that connects
late, or reconnects after a refresh, gets the true history and then the live updates."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..db import get_db, get_session_factory
from ..models import Invoice, ProcessingEvent, ProcessingRun
from . import serializers as views

router = APIRouter(prefix="/api/runs", tags=["runs"])

POLL_SECONDS = 0.15
HEARTBEAT_SECONDS = 15
FINISHED = {"completed", "failed", "interrupted"}


@router.get("/active")
def active_runs(db: Session = Depends(get_db)):
    rows = db.execute(
        select(ProcessingRun, Invoice).join(Invoice, Invoice.id == ProcessingRun.invoice_id)
        .where(ProcessingRun.status.in_(("queued", "running"))).order_by(ProcessingRun.started_at.desc())
    ).all()
    return {"runs": [{"id": run.id, "invoice_id": run.invoice_id, "kind": run.kind, "status": run.status,
                      "current_stage": run.current_stage, "file_name": invoice.file_name}
                     for run, invoice in rows]}


@router.get("/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db)):
    run = db.get(ProcessingRun, run_id)
    if run is None:
        raise HTTPException(404, "Run not found.")
    invoice = db.get(Invoice, run.invoice_id)
    return {**views.run_state(run), "invoice": views.invoice_summary(invoice)}


def _poll(run_id: str, after_seq: int) -> tuple[list[dict], str | None]:
    session = get_session_factory()()
    try:
        run = session.get(ProcessingRun, run_id)
        if run is None:
            return [], None
        events = session.scalars(
            select(ProcessingEvent)
            .where(ProcessingEvent.run_id == run_id, ProcessingEvent.seq > after_seq)
            .order_by(ProcessingEvent.seq)
        )
        return [views.event_view(event) for event in events], run.status
    finally:
        session.close()


@router.get("/{run_id}/events")
async def stream_run(run_id: str, request: Request, after: int = 0, last_event_id: str | None = Header(None)):
    """after lets a page that has just rebuilt its state skip what it already has.
    Last-Event-ID is what the browser sends by itself when a dropped stream reconnects."""
    initial = await run_in_threadpool(_poll, run_id, 0)
    if initial[1] is None:
        raise HTTPException(404, "Run not found.")

    async def events():
        seq = int(last_event_id) if last_event_id and last_event_id.isdigit() else after
        idle = 0.0
        while not await request.is_disconnected():
            rows, status = await run_in_threadpool(_poll, run_id, seq)
            for row in rows:
                seq = row["seq"]
                yield f"id: {seq}\nevent: stage\ndata: {json.dumps(row)}\n\n"
            if rows:
                idle = 0.0
            if status in FINISHED and not rows:
                yield f"event: done\ndata: {json.dumps({'status': status})}\n\n"
                return
            await asyncio.sleep(POLL_SECONDS)
            idle += POLL_SECONDS
            if idle >= HEARTBEAT_SECONDS:
                idle = 0.0
                yield ": keep-alive\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive",
    })
