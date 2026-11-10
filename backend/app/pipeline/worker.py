"""Runs pipelines in the background, and tidies up after a restart.

A small thread pool is deliberate: this is one process, so a task queue and a broker
would add moving parts for no benefit at this scale.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from .. import audit
from ..db import session_scope, utcnow
from ..models import Invoice, ProcessingRun
from .runner import StageRecorder, run_processing, run_revalidation

logger = logging.getLogger("invoiceai.worker")
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="pipeline")


def submit_processing(invoice_id: str, run_id: str, *, force_refresh: bool = False) -> None:
    _executor.submit(run_processing, invoice_id, run_id, force_refresh=force_refresh)


def submit_revalidation(invoice_id: str, run_id: str) -> None:
    _executor.submit(run_revalidation, invoice_id, run_id)


def recover_interrupted_runs() -> int:
    """Any run still open at startup died with the previous process. Its true state is
    unknown, so it is reported as interrupted and left for a person to retry."""
    with session_scope() as session:
        runs = list(session.scalars(select(ProcessingRun).where(ProcessingRun.status.in_(("queued", "running")))))
        ids = []
        for run in runs:
            invoice = session.get(Invoice, run.invoice_id)
            stage = run.current_stage or "file_validation"
            StageRecorder(session, run).fail(stage, "Processing was interrupted by a server restart.")
            run.status, run.finished_at, run.current_stage = "interrupted", utcnow(), None
            run.error = "Interrupted by a server restart."
            if run.kind != "revalidation":
                invoice.status = "FAILED"
            ids.append(invoice.id)
    for invoice_id in ids:
        audit.record("processing.interrupted", "Processing was interrupted by a server restart.", invoice_id=invoice_id)
    if ids:
        logger.warning("recovered_interrupted_runs count=%d", len(ids))
    return len(ids)
