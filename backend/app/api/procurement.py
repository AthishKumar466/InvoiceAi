"""Vendor master, purchase orders and CSV import."""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from .. import audit
from ..db import get_db
from ..imports import TEMPLATES, ImportResult, commit_import, template_csv, validate_csv
from ..models import Invoice, POAllocation, ProcurementDataset, PurchaseOrder, Vendor
from ..security import require_reviewer
from . import serializers as views
from .datasets import current_dataset

router = APIRouter(prefix="/api", tags=["procurement"])

MAX_CSV_BYTES = 2 * 1024 * 1024


@router.get("/vendors")
def list_vendors(
    db: Session = Depends(get_db), dataset: ProcurementDataset = Depends(current_dataset),
    q: str | None = None, status: str | None = None,
):
    query = select(Vendor).where(Vendor.dataset_id == dataset.id).order_by(Vendor.name)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(Vendor.name.ilike(like), Vendor.tax_id.ilike(like), Vendor.code.ilike(like)))
    if status:
        query = query.where(Vendor.status == status)
    vendors = list(db.scalars(query))
    invoices = dict(db.execute(select(Invoice.vendor_id, func.count()).group_by(Invoice.vendor_id)).all())
    orders = dict(db.execute(select(PurchaseOrder.vendor_id, func.count()).group_by(PurchaseOrder.vendor_id)).all())
    return {"items": [
        {**views.vendor_view(vendor), "invoice_count": invoices.get(vendor.id, 0), "po_count": orders.get(vendor.id, 0)}
        for vendor in vendors
    ]}


@router.get("/vendors/{vendor_id}")
def get_vendor(vendor_id: str, db: Session = Depends(get_db)):
    vendor = db.get(Vendor, vendor_id)
    if vendor is None:
        raise HTTPException(404, "Vendor not found.")
    orders = db.scalars(
        select(PurchaseOrder).where(PurchaseOrder.vendor_id == vendor_id)
        .options(joinedload(PurchaseOrder.vendor), selectinload(PurchaseOrder.line_items))
        .order_by(PurchaseOrder.po_date.desc())
    )
    invoices = db.scalars(
        select(Invoice).where(Invoice.vendor_id == vendor_id).order_by(Invoice.submitted_at.desc()).limit(20)
    )
    return {**views.vendor_view(vendor), "purchase_orders": [views.po_view(po) for po in orders],
            "invoices": [views.invoice_summary(item) for item in invoices]}


@router.get("/purchase-orders")
def list_purchase_orders(
    db: Session = Depends(get_db), dataset: ProcurementDataset = Depends(current_dataset),
    q: str | None = None, status: str | None = None,
    vendor_id: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=100),
):
    query = select(PurchaseOrder).join(Vendor).where(PurchaseOrder.dataset_id == dataset.id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(PurchaseOrder.po_number.ilike(like), Vendor.name.ilike(like),
                                PurchaseOrder.description.ilike(like)))
    if status:
        query = query.where(PurchaseOrder.status == status)
    if vendor_id:
        query = query.where(PurchaseOrder.vendor_id == vendor_id)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(
        query.options(joinedload(PurchaseOrder.vendor), selectinload(PurchaseOrder.line_items))
        .order_by(PurchaseOrder.po_date.desc()).offset((page - 1) * page_size).limit(page_size)
    ).unique()
    return {"items": [views.po_view(po) for po in rows], "total": total, "page": page, "page_size": page_size}


@router.get("/purchase-orders/{po_id}")
def get_purchase_order(po_id: int, db: Session = Depends(get_db)):
    po = db.scalar(
        select(PurchaseOrder).where(PurchaseOrder.id == po_id)
        .options(joinedload(PurchaseOrder.vendor), selectinload(PurchaseOrder.line_items))
    )
    if po is None:
        raise HTTPException(404, "Purchase order not found.")
    invoices = list(db.scalars(
        select(Invoice).where(Invoice.po_id == po_id).order_by(Invoice.submitted_at.desc())
    ))
    allocated = dict(db.execute(
        select(POAllocation.invoice_id, func.sum(POAllocation.amount))
        .where(POAllocation.po_id == po_id, POAllocation.status == "committed")
        .group_by(POAllocation.invoice_id)
    ).all())
    pending = [invoice for invoice in invoices if invoice.status == "NEEDS_REVIEW"]
    pending_value = sum((invoice.subtotal or invoice.total_amount or Decimal("0") for invoice in pending), Decimal("0"))
    return {
        **views.po_view(po, with_lines=True),
        "invoices": [
            {**views.invoice_summary(invoice), "allocated_amount": views.money(allocated.get(invoice.id))}
            for invoice in invoices
        ],
        "pending_review_value": views.money(pending_value),
    }


@router.get("/procurement/templates/{kind}")
def download_template(kind: str):
    if kind not in TEMPLATES:
        raise HTTPException(404, "Unknown template.")
    return Response(template_csv(kind), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="invoiceai_{kind}_template.csv"',
    })


def _import_payload(result: ImportResult, committed: bool = False) -> dict:
    rows = [{key: (str(value) if not isinstance(value, (str, int, list, type(None))) else value)
             for key, value in row.items()} for row in result.rows[:200]]
    return {"kind": result.kind, "valid": result.valid, "committed": committed, "row_count": len(result.rows),
            "rows": rows, "errors": result.errors[:200], "warnings": result.warnings[:50]}


async def _read_csv(file: UploadFile) -> bytes:
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(415, "Please upload a .csv file.")
    content = await file.read(MAX_CSV_BYTES + 1)
    if len(content) > MAX_CSV_BYTES:
        raise HTTPException(413, "This CSV is larger than the 2 MB limit.")
    return content


@router.post("/procurement/import/preview")
async def preview_import(
    kind: str = Form(...), file: UploadFile = File(...), db: Session = Depends(get_db),
    dataset: ProcurementDataset = Depends(current_dataset),
):
    if kind not in TEMPLATES:
        raise HTTPException(422, "Unknown import type.")
    return _import_payload(validate_csv(db, kind, await _read_csv(file), dataset))


@router.post("/procurement/import/commit")
async def run_import(
    request: Request, kind: str = Form(...), file: UploadFile = File(...), db: Session = Depends(get_db),
    dataset: ProcurementDataset = Depends(current_dataset),
):
    reviewer = require_reviewer(request)
    if kind not in TEMPLATES:
        raise HTTPException(422, "Unknown import type.")
    result = commit_import(db, kind, await _read_csv(file), dataset)
    if result.valid:
        audit.record("procurement.imported",
                     f"{reviewer} imported {len(result.rows)} {kind.replace('_', ' ')} records into {dataset.name}.",
                     actor=reviewer, detail={"kind": kind, "rows": len(result.rows), "dataset_id": dataset.id})
    return _import_payload(result, committed=result.valid)
