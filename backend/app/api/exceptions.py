"""The exceptions centre: open work items across all invoices."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..db import get_db
from ..models import Invoice, InvoiceException, ProcurementDataset
from ..review import ReviewError, resolve_exception
from ..security import require_reviewer
from . import serializers as views
from .datasets import current_dataset

router = APIRouter(prefix="/api/exceptions", tags=["exceptions"])

TYPE_LABELS = {
    "confirmed_duplicate": "Confirmed duplicates",
    "possible_duplicate": "Possible duplicates",
    "missing_field": "Missing fields",
    "unreadable_field": "Unreadable fields",
    "vendor_mismatch": "Vendor mismatches",
    "po_mismatch": "PO mismatches",
    "partial_match": "Partial matches",
    "amount_discrepancy": "Amount discrepancies",
    "extraction_uncertainty": "Extraction uncertainty",
}


@router.get("")
def list_exceptions(
    db: Session = Depends(get_db),
    dataset: ProcurementDataset = Depends(current_dataset),
    status: str = Query("open", pattern="^(open|resolved|all)$"),
    exception_type: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    query = select(InvoiceException).join(Invoice, Invoice.id == InvoiceException.invoice_id).where(
        Invoice.dataset_id == dataset.id
    )
    if status != "all":
        query = query.where(InvoiceException.status == status)
    if exception_type:
        query = query.where(InvoiceException.exception_type == exception_type)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(
        query.options(joinedload(InvoiceException.invoice).joinedload(Invoice.vendor))
        .order_by(InvoiceException.severity.asc(), InvoiceException.created_at.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).unique()
    counts = dict(db.execute(
        select(InvoiceException.exception_type, func.count())
        .join(Invoice, Invoice.id == InvoiceException.invoice_id)
        .where(InvoiceException.status == "open", Invoice.dataset_id == dataset.id)
        .group_by(InvoiceException.exception_type)
    ).all())
    return {
        "items": [views.exception_view(row) for row in rows],
        "total": total, "page": page, "page_size": page_size,
        "types": [{"type": key, "label": label, "open": counts.get(key, 0)} for key, label in TYPE_LABELS.items()],
    }


class ResolveRequest(BaseModel):
    note: str = Field(min_length=1, max_length=2000)


@router.post("/{exception_id}/resolve")
def resolve(exception_id: int, body: ResolveRequest, request: Request, db: Session = Depends(get_db)):
    reviewer = require_reviewer(request)
    try:
        item = resolve_exception(db, exception_id, reviewer=reviewer, note=body.note)
    except ReviewError as error:
        raise HTTPException(error.status_code, error.message)
    return views.exception_view(item)
