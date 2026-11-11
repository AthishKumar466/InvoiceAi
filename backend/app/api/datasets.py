"""Procurement datasets: list, upload a spreadsheet as a new one, export, delete."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..config import SAMPLE_DATA_DIR
from ..datasets import HEADER, counts, resolve
from ..db import get_db
from ..imports import (
    KINDS,
    SHEET_TITLES,
    WorkbookResult,
    check_name,
    create_dataset,
    export_workbook,
    suggested_name,
    template_workbook,
    validate_workbook,
)
from ..models import ProcurementDataset, PurchaseOrder, Vendor
from ..security import require_reviewer
from . import serializers as views

router = APIRouter(prefix="/api/datasets", tags=["datasets"])

MAX_WORKBOOK_BYTES = 5 * 1024 * 1024
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PREVIEW_ROWS = 6


def current_dataset(request: Request, db: Session = Depends(get_db)) -> ProcurementDataset:
    """The dataset the browser is working in, from the X-Dataset-Id header."""
    return resolve(db, request.headers.get(HEADER))


def dataset_view(dataset: ProcurementDataset, tally: dict[str, int] | None = None) -> dict[str, Any]:
    tally = tally or {}
    return {
        "id": dataset.id,
        "name": dataset.name,
        "description": dataset.description,
        "source": dataset.source,
        "file_name": dataset.file_name,
        "created_by": dataset.created_by,
        "created_at": views.stamp(dataset.created_at),
        "vendors": tally.get("vendors", 0),
        "purchase_orders": tally.get("purchase_orders", 0),
        "po_lines": tally.get("po_lines", 0),
        "invoices": tally.get("invoices", 0),
        "deletable": dataset.source == "upload" and not tally.get("invoices"),
    }


@router.get("")
def list_datasets(db: Session = Depends(get_db)):
    resolve(db, None)  # makes sure the default exists, for a brand new database
    db.commit()
    tally = counts(db)
    rows = db.scalars(select(ProcurementDataset).order_by(
        (ProcurementDataset.source != "demo"), ProcurementDataset.created_at
    ))
    return {"items": [dataset_view(dataset, tally.get(dataset.id)) for dataset in rows]}


@router.get("/sample")
def download_sample_workbook():
    """A second company's data, ready to upload, for trying the feature."""
    path = SAMPLE_DATA_DIR / "procurement" / "sample_client_procurement.xlsx"
    if not path.exists():
        raise HTTPException(404, "The sample workbook has not been generated.")
    return Response(path.read_bytes(), media_type=XLSX, headers={
        "Content-Disposition": 'attachment; filename="sample_client_procurement.xlsx"',
    })


@router.get("/template")
def download_template():
    return Response(template_workbook(), media_type=XLSX, headers={
        "Content-Disposition": 'attachment; filename="invoiceai_procurement_template.xlsx"',
    })


async def _read_workbook_upload(file: UploadFile) -> bytes:
    name = (file.filename or "").lower()
    if name.endswith((".xls", ".csv", ".ods", ".numbers")):
        raise HTTPException(415, "Please save the spreadsheet as an Excel workbook (.xlsx) and upload that.")
    if not name.endswith(".xlsx"):
        raise HTTPException(415, "Please upload an Excel workbook (.xlsx).")
    content = await file.read(MAX_WORKBOOK_BYTES + 1)
    if len(content) > MAX_WORKBOOK_BYTES:
        raise HTTPException(413, "This workbook is larger than the 5 MB limit.")
    if not content:
        raise HTTPException(422, "This file is empty.")
    return content


def _display(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, list):
        return "|".join(str(item) for item in value)
    return str(value)


def _payload(result: WorkbookResult, *, file_name: str | None, name_problem: str | None = None,
             dataset: ProcurementDataset | None = None) -> dict[str, Any]:
    sheets = []
    for kind in KINDS:
        sheet = result.sheets.get(kind)
        rows = sheet.rows if sheet else []
        sheets.append({
            "kind": kind,
            "label": SHEET_TITLES[kind],
            "title": result.titles.get(kind),
            "row_count": len(rows),
            "error_count": sum(1 for error in result.errors if error.get("sheet") == (sheet.sheet if sheet else None)),
            "rows": [{key: _display(value) for key, value in row.items() if key != "po_id"} for row in rows[:PREVIEW_ROWS]],
        })
    return {
        "valid": result.valid and name_problem is None,
        "file_name": file_name,
        "suggested_name": suggested_name(file_name),
        "sheets": sheets,
        "errors": result.errors[:150],
        "error_total": len(result.errors),
        "warnings": result.warnings[:50],
        "name_problem": name_problem,
        "dataset": dataset_view(dataset, {"vendors": len(result.sheets["vendors"].rows),
                                          "purchase_orders": len(result.sheets["purchase_orders"].rows),
                                          "po_lines": len(result.sheets["po_line_items"].rows)}) if dataset else None,
    }


@router.post("/preview")
async def preview_dataset(file: UploadFile = File(...), name: str | None = Form(None), db: Session = Depends(get_db)):
    """Reads and validates a workbook without saving anything."""
    content = await _read_workbook_upload(file)
    result = validate_workbook(content)
    problem = check_name(db, name) if name is not None else None
    return _payload(result, file_name=file.filename, name_problem=problem)


@router.post("", status_code=201)
async def upload_dataset(
    request: Request, file: UploadFile = File(...), name: str = Form(...), description: str | None = Form(None),
    db: Session = Depends(get_db),
):
    reviewer = require_reviewer(request)
    content = await _read_workbook_upload(file)
    result, dataset = create_dataset(db, content, name=name, description=description,
                                     file_name=file.filename, actor=reviewer)
    if dataset is None:
        problem = next((e["message"] for e in result.errors if e.get("column") == "name"), None)
        raise HTTPException(422, problem or f"The workbook has {len(result.errors)} problem(s). Nothing was saved.")
    audit.record(
        "dataset.created",
        f"{reviewer} created dataset \"{dataset.name}\" from {file.filename}: "
        f"{len(result.sheets['vendors'].rows)} vendors, {len(result.sheets['purchase_orders'].rows)} POs, "
        f"{len(result.sheets['po_line_items'].rows)} PO lines.",
        actor=reviewer, detail={"dataset_id": dataset.id, "sha256": dataset.file_sha256},
    )
    return _payload(result, file_name=file.filename, dataset=dataset)


def _get(db: Session, dataset_id: int) -> ProcurementDataset:
    dataset = db.get(ProcurementDataset, dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset not found.")
    return dataset


@router.get("/{dataset_id}/export")
def export_dataset(dataset_id: int, db: Session = Depends(get_db)):
    dataset = _get(db, dataset_id)
    slug = "".join(char if char.isalnum() else "_" for char in dataset.name.lower()).strip("_") or "dataset"
    return Response(export_workbook(db, dataset), media_type=XLSX, headers={
        "Content-Disposition": f'attachment; filename="{slug[:60]}_procurement.xlsx"',
    })


@router.delete("/{dataset_id}")
def delete_dataset(dataset_id: int, request: Request, db: Session = Depends(get_db)):
    """Only an uploaded dataset that no invoice was checked against can be deleted, so the
    data behind every past decision stays available."""
    reviewer = require_reviewer(request)
    dataset = _get(db, dataset_id)
    if dataset.source == "demo":
        raise HTTPException(409, "The demo dataset cannot be deleted.")
    invoices = counts(db).get(dataset.id, {}).get("invoices", 0)
    if invoices:
        raise HTTPException(409, f"{invoices} invoice(s) were checked against this dataset, so it is kept for the audit trail.")
    for order in db.scalars(select(PurchaseOrder).where(PurchaseOrder.dataset_id == dataset.id)):
        db.delete(order)
    db.flush()
    for vendor in db.scalars(select(Vendor).where(Vendor.dataset_id == dataset.id)):
        db.delete(vendor)
    # The dataset has no ORM relationships to order the deletes, so each level is flushed.
    db.flush()
    name = dataset.name
    db.delete(dataset)
    db.commit()
    audit.record("dataset.deleted", f"{reviewer} deleted dataset \"{name}\".", actor=reviewer,
                 detail={"dataset_id": dataset_id})
    return {"ok": True}
