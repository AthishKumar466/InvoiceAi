"""Accepts a document into the system and creates its processing run."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime

from sqlalchemy.orm import Session

from .. import audit
from ..datasets import default_dataset
from ..models import Invoice, ProcessingRun, ProcurementDataset
from ..storage import save_document, storage_key


def safe_filename(name: str | None) -> str:
    """Display only, since stored files are named by hash. Removes path parts and
    control characters."""
    base = (name or "invoice.pdf").replace("\\", "/").rsplit("/", 1)[-1]
    base = re.sub(r"[^\w.\- ()]", "_", base).strip(" .") or "invoice.pdf"
    return base[:200]


def register_document(
    session: Session, file_name: str | None, data: bytes, *, source: str = "upload",
    actor: str = "system", submitted_at: datetime | None = None, dataset: ProcurementDataset | None = None,
) -> tuple[Invoice, ProcessingRun]:
    """dataset is the procurement data the invoice will be checked against. It is fixed
    here, at intake, so reprocessing later gives a decision against the same data."""
    dataset = dataset or default_dataset(session)
    sha256 = hashlib.sha256(data).hexdigest()
    key = storage_key(sha256)
    save_document(key, data)
    fields = {"submitted_at": submitted_at} if submitted_at else {}
    invoice = Invoice(
        file_name=safe_filename(file_name), file_sha256=sha256, file_size=len(data),
        storage_key=key, source=source, status="RECEIVED", dataset_id=dataset.id, **fields,
    )
    session.add(invoice)
    session.flush()
    run = ProcessingRun(invoice_id=invoice.id, kind="initial", status="queued")
    session.add(run)
    session.commit()
    audit.record("invoice.uploaded",
                 f"Received {invoice.file_name} ({len(data):,} bytes), to be checked against {dataset.name}.",
                 invoice_id=invoice.id, actor=actor,
                 detail={"sha256": sha256, "source": source, "dataset_id": dataset.id})
    return invoice, run
