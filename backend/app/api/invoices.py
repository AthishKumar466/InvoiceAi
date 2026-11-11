"""Invoice endpoints: upload, listing, detail, documents and review actions."""
from __future__ import annotations

import json
from collections import OrderedDict
from datetime import date
from threading import Lock
from typing import Any

import pymupdf
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from .. import audit
from ..config import SAMPLE_DATA_DIR, get_settings
from ..datasets import HEADER, resolve
from ..db import get_db
from ..models import (
    AuditEvent,
    Decision,
    Invoice,
    InvoiceException,
    ProcessingRun,
    ProcurementDataset,
    PurchaseOrder,
    ReviewAction,
    ValidationResult,
    Vendor,
)
from ..pipeline.intake import register_document
from ..pipeline.worker import submit_processing, submit_revalidation
from ..review import ReviewError, add_comment, apply_corrections, submit_review
from ..security import check_upload_rate, read_session, require_reviewer
from ..storage import load_document
from . import serializers as views
from .datasets import current_dataset

router = APIRouter(prefix="/api/invoices", tags=["invoices"])

SORTABLE = {
    "invoice_number": Invoice.invoice_number,
    "vendor": func.coalesce(Vendor.name, Invoice.vendor_name_raw),
    "invoice_date": Invoice.invoice_date,
    "due_date": Invoice.due_date,
    "po_reference": Invoice.po_reference,
    "currency": Invoice.currency,
    "total_amount": Invoice.total_amount,
    "status": Invoice.status,
    "submitted_at": Invoice.submitted_at,
}
PAGE_DPI_CHOICES = (96, 144, 216)


def _get_invoice(db: Session, invoice_id: str) -> Invoice:
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(404, "Invoice not found.")
    return invoice


def _raise(error: ReviewError):
    raise HTTPException(error.status_code, error.message)


@router.post("/upload", status_code=201)
async def upload_invoice(
    request: Request, file: UploadFile = File(...), dataset_id: str | None = Form(None), db: Session = Depends(get_db),
):
    """dataset_id names the procurement data to check against. The page sends it
    explicitly; without it the X-Dataset-Id header, then the default, is used."""
    check_upload_rate(request)
    dataset = resolve(db, dataset_id or request.headers.get(HEADER))
    settings = get_settings()
    name = file.filename or ""
    if not name.lower().endswith(".pdf"):
        raise HTTPException(415, "Only PDF files are accepted.")
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"This file is larger than the {settings.max_upload_mb} MB limit.")
    if not data:
        raise HTTPException(422, "This file is empty.")
    if not data.lstrip()[:5].startswith(b"%PDF-"):
        raise HTTPException(415, "This file is not a valid PDF.")
    invoice, run = register_document(db, name, data, source="upload", actor=read_session(request) or "system",
                                     dataset=dataset)
    submit_processing(invoice.id, run.id)
    return {"invoice_id": invoice.id, "run_id": run.id, "dataset_id": dataset.id}


def _samples() -> list[dict[str, Any]]:
    manifest = SAMPLE_DATA_DIR / "canonical" / "invoices.json"
    if not manifest.exists():
        return []
    return [entry for entry in json.loads(manifest.read_text()) if entry["group"] == "demo"]


@router.get("/samples")
def list_samples():
    """The prepared demo invoices, so a visitor can try the app without any files."""
    return {"items": [
        {"key": entry["key"], "title": entry["title"], "file_name": entry["file"].rsplit("/", 1)[-1],
         "expected_outcome": entry["expected_outcome"], "expected_reason": entry["expected_reason"],
         "scanned": entry["scanned"], "upload_after": entry["upload_after"]}
        for entry in _samples()
    ]}


def _sample_bytes(key: str) -> tuple[dict[str, Any], bytes]:
    entry = next((item for item in _samples() if item["key"] == key), None)
    if entry is None:
        raise HTTPException(404, "Sample not found.")
    return entry, (SAMPLE_DATA_DIR / entry["file"]).read_bytes()


@router.get("/samples/{key}/file")
def download_sample(key: str):
    entry, data = _sample_bytes(key)
    name = entry["file"].rsplit("/", 1)[-1]
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/samples/{key}/process", status_code=201)
def process_sample(
    key: str, request: Request, db: Session = Depends(get_db), dataset: ProcurementDataset = Depends(current_dataset),
):
    """Exactly what an upload does, with the file supplied by the server. It is checked
    against the selected dataset, which may give a different result from the demo one."""
    check_upload_rate(request)
    entry, data = _sample_bytes(key)
    invoice, run = register_document(db, entry["file"].rsplit("/", 1)[-1], data, source="upload",
                                     actor=read_session(request) or "system", dataset=dataset)
    submit_processing(invoice.id, run.id)
    return {"invoice_id": invoice.id, "run_id": run.id, "dataset_id": dataset.id}


class HashCheck(BaseModel):
    sha256: str = Field(min_length=64, max_length=64)


@router.post("/check-hash")
def check_hash(body: HashCheck, db: Session = Depends(get_db), dataset: ProcurementDataset = Depends(current_dataset)):
    """Lets the upload page warn about an exact resubmission before it happens. Like the
    duplicate rules, it looks only at invoices of the same company."""
    matches = list(db.scalars(
        select(Invoice).where(Invoice.file_sha256 == body.sha256.lower(), Invoice.dataset_id == dataset.id)
        .order_by(Invoice.submitted_at)
    ))
    return {"exists": bool(matches), "matches": [views.invoice_summary(item) for item in matches[:3]]}


@router.get("")
def list_invoices(
    db: Session = Depends(get_db),
    dataset: ProcurementDataset = Depends(current_dataset),
    q: str | None = None,
    status: str | None = None,
    source: str | None = None,
    vendor_id: str | None = None,
    currency: str | None = None,
    submitted_from: date | None = None,
    submitted_to: date | None = None,
    sort: str = "submitted_at",
    direction: str = Query("desc", pattern="^(asc|desc)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(15, ge=1, le=100),
):
    query = select(Invoice).outerjoin(Vendor, Invoice.vendor_id == Vendor.id).outerjoin(
        PurchaseOrder, Invoice.po_id == PurchaseOrder.id
    ).where(Invoice.dataset_id == dataset.id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(
            Invoice.invoice_number.ilike(like), Invoice.vendor_name_raw.ilike(like), Vendor.name.ilike(like),
            Invoice.po_reference.ilike(like), PurchaseOrder.po_number.ilike(like), Invoice.file_name.ilike(like),
        ))
    if status:
        query = query.where(Invoice.status.in_(status.split(",")))
    if source:
        query = query.where(Invoice.source == source)
    if vendor_id:
        query = query.where(Invoice.vendor_id == vendor_id)
    if currency:
        query = query.where(Invoice.currency == currency)
    if submitted_from:
        query = query.where(func.date(Invoice.submitted_at) >= submitted_from)
    if submitted_to:
        query = query.where(func.date(Invoice.submitted_at) <= submitted_to)

    total = db.scalar(select(func.count()).select_from(query.subquery()))
    column = SORTABLE.get(sort, Invoice.submitted_at)
    order = desc(column) if direction == "desc" else asc(column)
    rows = db.scalars(
        query.options(joinedload(Invoice.vendor), joinedload(Invoice.purchase_order))
        .order_by(order.nulls_last(), Invoice.submitted_at.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).unique()
    return {
        "items": [views.invoice_summary(row) for row in rows],
        "total": total, "page": page, "page_size": page_size,
    }


@router.get("/facets")
def invoice_facets(db: Session = Depends(get_db), dataset: ProcurementDataset = Depends(current_dataset)):
    """Values for the Inbox filter menus."""
    vendors = db.execute(
        select(Vendor.id, Vendor.name).join(Invoice, Invoice.vendor_id == Vendor.id)
        .where(Invoice.dataset_id == dataset.id).distinct().order_by(Vendor.name)
    ).all()
    currencies = db.scalars(select(Invoice.currency).where(
        Invoice.currency.is_not(None), Invoice.dataset_id == dataset.id).distinct()).all()
    return {"vendors": [{"id": v.id, "name": v.name} for v in vendors], "currencies": sorted(currencies)}


def _latest_validation(db: Session, invoice_id: str) -> list[ValidationResult]:
    latest = db.scalar(
        select(ValidationResult.run_id).where(ValidationResult.invoice_id == invoice_id)
        .order_by(ValidationResult.id.desc()).limit(1)
    )
    if latest is None:
        return []
    return list(db.scalars(
        select(ValidationResult).where(ValidationResult.run_id == latest).order_by(ValidationResult.id)
    ))


@router.get("/{invoice_id}")
def get_invoice(invoice_id: str, db: Session = Depends(get_db)):
    invoice = db.scalar(
        select(Invoice).where(Invoice.id == invoice_id).options(
            selectinload(Invoice.line_items), joinedload(Invoice.vendor), joinedload(Invoice.purchase_order)
        )
    )
    if invoice is None:
        raise HTTPException(404, "Invoice not found.")
    decisions = list(db.scalars(
        select(Decision).where(Decision.invoice_id == invoice.id).order_by(Decision.id.desc())
    ))
    runs = list(db.scalars(
        select(ProcessingRun).where(ProcessingRun.invoice_id == invoice.id).order_by(ProcessingRun.started_at.desc())
    ))
    exceptions = list(db.scalars(
        select(InvoiceException).where(InvoiceException.invoice_id == invoice.id).order_by(InvoiceException.id)
    ))
    reviews = list(db.scalars(
        select(ReviewAction).where(ReviewAction.invoice_id == invoice.id).order_by(ReviewAction.id.desc())
    ))
    payload: dict[str, Any] = views.invoice_summary(invoice)
    payload.update({
        "vendor_name_raw": invoice.vendor_name_raw,
        "vendor_tax_id_raw": invoice.vendor_tax_id_raw,
        "vendor": views.vendor_view(invoice.vendor) if invoice.vendor else None,
        "subtotal": views.money(invoice.subtotal),
        "tax_amount": views.money(invoice.tax_amount),
        "page_count": invoice.page_count,
        "file_size": invoice.file_size,
        "file_sha256": invoice.file_sha256,
        "extraction_model": invoice.extraction_model,
        "extraction": invoice.extraction,
        "evidence": invoice.evidence,
        "line_items": [
            {"line_no": line.line_no, "sku": line.sku, "description": line.description,
             "quantity": views.quantity(line.quantity), "unit_price": views.money(line.unit_price),
             "line_total": views.money(line.line_total), "match_status": line.match_status,
             "match_score": line.match_score}
            for line in invoice.line_items
        ],
        "po_comparison": views.po_comparison(invoice),
        "decision": views.decision_view(decisions[0]) if decisions else None,
        "decision_history": [views.decision_view(item) for item in decisions],
        "validation": [views.validation_view(item) for item in _latest_validation(db, invoice.id)],
        "runs": [{"id": run.id, "kind": run.kind, "status": run.status, "started_at": views.stamp(run.started_at),
                  "finished_at": views.stamp(run.finished_at)} for run in runs],
        "exceptions": [views.exception_view(item) for item in exceptions],
        "reviews": [views.review_view(item) for item in reviews],
    })
    return payload


@router.get("/{invoice_id}/extraction")
def get_extraction(invoice_id: str, db: Session = Depends(get_db)):
    invoice = _get_invoice(db, invoice_id)
    return {
        "source": invoice.extraction_source, "method": invoice.extraction_method,
        "model": invoice.extraction_model, "evidence_score": invoice.evidence_score,
        "extraction": invoice.extraction, "evidence": invoice.evidence,
    }


@router.get("/{invoice_id}/validation")
def get_validation(invoice_id: str, db: Session = Depends(get_db)):
    _get_invoice(db, invoice_id)
    return {"results": [views.validation_view(item) for item in _latest_validation(db, invoice_id)]}


@router.get("/{invoice_id}/po-match")
def get_po_match(invoice_id: str, db: Session = Depends(get_db)):
    return {"comparison": views.po_comparison(_get_invoice(db, invoice_id))}


@router.get("/{invoice_id}/decision")
def get_decision(invoice_id: str, db: Session = Depends(get_db)):
    _get_invoice(db, invoice_id)
    rows = db.scalars(select(Decision).where(Decision.invoice_id == invoice_id).order_by(Decision.id.desc()))
    return {"decisions": [views.decision_view(item) for item in rows]}


@router.get("/{invoice_id}/audit")
def get_invoice_audit(invoice_id: str, db: Session = Depends(get_db)):
    _get_invoice(db, invoice_id)
    rows = db.scalars(select(AuditEvent).where(AuditEvent.invoice_id == invoice_id).order_by(AuditEvent.id))
    return {"events": [views.audit_view(item) for item in rows]}


@router.get("/{invoice_id}/file")
def get_file(invoice_id: str, db: Session = Depends(get_db)):
    invoice = _get_invoice(db, invoice_id)
    try:
        data = load_document(invoice.storage_key)
    except Exception as error:
        raise HTTPException(404, "The original document is not available.") from error
    return Response(
        data, media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{invoice.file_name}"',
                 "X-Content-Type-Options": "nosniff"},
    )


_page_cache: OrderedDict[tuple[str, int, int], bytes] = OrderedDict()
_page_cache_lock = Lock()
PAGE_CACHE_ENTRIES = 48


def _render_page(key: str, sha256: str, page: int, dpi: int) -> bytes:
    cache_key = (sha256, page, dpi)
    with _page_cache_lock:
        if cache_key in _page_cache:
            _page_cache.move_to_end(cache_key)
            return _page_cache[cache_key]
    try:
        document = pymupdf.open(stream=load_document(key), filetype="pdf")
    except Exception as error:
        raise HTTPException(422, "This document cannot be displayed.") from error
    try:
        if not 1 <= page <= document.page_count:
            raise HTTPException(404, "That page does not exist.")
        image = document[page - 1].get_pixmap(dpi=dpi, alpha=False).tobytes("png")
    finally:
        document.close()
    with _page_cache_lock:
        _page_cache[cache_key] = image
        while len(_page_cache) > PAGE_CACHE_ENTRIES:
            _page_cache.popitem(last=False)
    return image


@router.get("/{invoice_id}/pages/{page}")
def get_page(invoice_id: str, page: int, dpi: int = 144, db: Session = Depends(get_db)):
    """Pages are rendered on the server, so highlights line up exactly with what
    extraction saw, and the browser needs no PDF engine."""
    invoice = _get_invoice(db, invoice_id)
    chosen = min(PAGE_DPI_CHOICES, key=lambda value: abs(value - dpi))
    image = _render_page(invoice.storage_key, invoice.file_sha256, page, chosen)
    return Response(image, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


class ProcessRequest(BaseModel):
    force_refresh: bool = False


@router.post("/{invoice_id}/process", status_code=202)
def reprocess(invoice_id: str, body: ProcessRequest, request: Request, db: Session = Depends(get_db)):
    """Runs the whole pipeline again. force_refresh is the only way past the extraction
    cache, so it is an explicit action and it is recorded."""
    reviewer = require_reviewer(request)
    invoice = _get_invoice(db, invoice_id)
    active = db.scalar(select(ProcessingRun).where(
        ProcessingRun.invoice_id == invoice.id, ProcessingRun.status.in_(("queued", "running"))
    ))
    if active is not None:
        return {"run_id": active.id, "already_running": True}
    run = ProcessingRun(invoice_id=invoice.id, kind="reprocess", status="queued")
    db.add(run)
    db.commit()
    audit.record("processing.requested", f"{reviewer} requested reprocessing.", invoice_id=invoice.id, actor=reviewer,
                 detail={"force_refresh": body.force_refresh})
    submit_processing(invoice.id, run.id, force_refresh=body.force_refresh)
    return {"run_id": run.id, "already_running": False}


class CorrectionRequest(BaseModel):
    fields: dict[str, Any] = Field(default_factory=dict)
    line_items: list[dict[str, Any]] = Field(default_factory=list)
    comment: str | None = None


@router.post("/{invoice_id}/corrections", status_code=202)
def correct_invoice(invoice_id: str, body: CorrectionRequest, request: Request, db: Session = Depends(get_db)):
    reviewer = require_reviewer(request)
    try:
        run = apply_corrections(db, invoice_id, fields=body.fields, line_items=body.line_items,
                                reviewer=reviewer, comment=body.comment)
    except ReviewError as error:
        _raise(error)
    submit_revalidation(invoice_id, run.id)
    return {"run_id": run.id}


class ReviewRequest(BaseModel):
    action: str
    comment: str | None = None
    override: bool = False


@router.post("/{invoice_id}/review")
def review_invoice(invoice_id: str, body: ReviewRequest, request: Request, db: Session = Depends(get_db)):
    reviewer = require_reviewer(request)
    try:
        decision = submit_review(db, invoice_id, action=body.action, reviewer=reviewer,
                                 comment=body.comment, override=body.override)
    except ReviewError as error:
        _raise(error)
    return {"decision": views.decision_view(decision)}


class CommentRequest(BaseModel):
    comment: str = Field(min_length=1, max_length=2000)


@router.post("/{invoice_id}/comments", status_code=201)
def comment_on_invoice(invoice_id: str, body: CommentRequest, request: Request, db: Session = Depends(get_db)):
    reviewer = require_reviewer(request)
    try:
        add_comment(db, invoice_id, reviewer=reviewer, comment=body.comment)
    except ReviewError as error:
        _raise(error)
    return {"ok": True}
