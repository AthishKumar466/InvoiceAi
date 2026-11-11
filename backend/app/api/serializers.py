"""Turns database rows into API payloads. Money always leaves as a string, because
JSON numbers are floats and would undo the exactness the rest of the system keeps."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from ..models import (
    AuditEvent,
    Decision,
    Invoice,
    InvoiceException,
    POLineItem,
    ProcessingEvent,
    ProcessingRun,
    PurchaseOrder,
    ReviewAction,
    ValidationResult,
    Vendor,
)
from ..rules.po_match import net_unit_price
from ..rules.types import STAGES, pct
from ..extraction.schema import ExtractedInvoice


def money(value: Decimal | None) -> str | None:
    return None if value is None else f"{value.quantize(Decimal('0.01'))}"


def quantity(value: Decimal | None) -> str | None:
    if value is None:
        return None
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def stamp(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def day(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


def vendor_label(invoice: Invoice) -> str | None:
    return invoice.vendor.name if invoice.vendor else invoice.vendor_name_raw


def invoice_summary(invoice: Invoice) -> dict[str, Any]:
    return {
        "id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "vendor_name": vendor_label(invoice),
        "vendor_id": invoice.vendor_id,
        "vendor_verified": invoice.vendor_id is not None,
        "invoice_date": day(invoice.invoice_date),
        "due_date": day(invoice.due_date),
        "po_reference": invoice.po_reference,
        "po_number": invoice.purchase_order.po_number if invoice.purchase_order else None,
        "currency": invoice.currency,
        "total_amount": money(invoice.total_amount),
        "status": invoice.status,
        "review_state": invoice.review_state,
        "source": invoice.source,
        "file_name": invoice.file_name,
        "extraction_source": invoice.extraction_source,
        "extraction_method": invoice.extraction_method,
        "extraction_model": invoice.extraction_model,
        "evidence_score": invoice.evidence_score,
        "dataset_id": invoice.dataset_id,
        "dataset_name": invoice.dataset.name if invoice.dataset else None,
        "submitted_at": stamp(invoice.submitted_at),
        "decided_at": stamp(invoice.decided_at),
        "processing_ms": invoice.processing_ms,
    }


def decision_view(decision: Decision) -> dict[str, Any]:
    return {
        "id": decision.id,
        "outcome": decision.outcome,
        "recommended_outcome": decision.recommended_outcome,
        "summary": decision.summary,
        "reasons": decision.reasons,
        "rules_executed": decision.rules_executed,
        "calculations": decision.calculations,
        "decided_by": decision.decided_by,
        "is_current": decision.is_current,
        "run_id": decision.run_id,
        "created_at": stamp(decision.created_at),
    }


def validation_view(result: ValidationResult) -> dict[str, Any]:
    return {
        "code": result.rule_code,
        "name": result.rule_name,
        "stage": result.stage,
        "outcome": result.outcome,
        "message": result.message,
        "evidence": result.evidence,
        "calculation": result.calculation,
    }


def review_view(action: ReviewAction) -> dict[str, Any]:
    return {
        "id": action.id,
        "action": action.action,
        "reviewer": action.reviewer,
        "field": action.field,
        "old_value": action.old_value,
        "new_value": action.new_value,
        "comment": action.comment,
        "is_override": action.is_override,
        "created_at": stamp(action.created_at),
    }


def audit_view(event: AuditEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "invoice_id": event.invoice_id,
        "event_type": event.event_type,
        "actor": event.actor,
        "summary": event.summary,
        "detail": event.detail,
        "entry_hash": event.entry_hash,
        "created_at": stamp(event.created_at),
    }


def exception_view(item: InvoiceException) -> dict[str, Any]:
    invoice = item.invoice
    return {
        "id": item.id,
        "invoice_id": item.invoice_id,
        "invoice_number": invoice.invoice_number,
        "vendor_name": vendor_label(invoice),
        "invoice_status": invoice.status,
        "currency": invoice.currency,
        "total_amount": money(invoice.total_amount),
        "source": invoice.source,
        "exception_type": item.exception_type,
        "severity": item.severity,
        "rule_code": item.rule_code,
        "title": item.title,
        "detail": item.detail,
        "status": item.status,
        "resolved_by": item.resolved_by,
        "resolved_at": stamp(item.resolved_at),
        "resolution": item.resolution,
        "created_at": stamp(item.created_at),
    }


def vendor_view(vendor: Vendor) -> dict[str, Any]:
    return {
        "id": vendor.id,
        "code": vendor.code,
        "dataset_id": vendor.dataset_id,
        "name": vendor.name,
        "tax_id": vendor.tax_id,
        "address": vendor.address,
        "country": vendor.country,
        "allowed_currencies": vendor.allowed_currencies,
        "status": vendor.status,
        "status_reason": vendor.status_reason,
        "payment_terms_days": vendor.payment_terms_days,
        "contact_email": vendor.contact_email,
        "is_demo": vendor.is_demo,
    }


def po_line_view(line: POLineItem) -> dict[str, Any]:
    return {
        "id": line.id,
        "line_no": line.line_no,
        "sku": line.sku,
        "description": line.description,
        "unit": line.unit,
        "quantity": quantity(line.quantity),
        "unit_price": money(line.unit_price),
        "line_total": money(line.line_total),
        "consumed_quantity": quantity(line.consumed_quantity),
        "consumed_amount": money(line.consumed_amount),
        "remaining_quantity": quantity(line.quantity - line.consumed_quantity),
        "remaining_amount": money(line.line_total - line.consumed_amount),
    }


def po_view(po: PurchaseOrder, *, with_lines: bool = False) -> dict[str, Any]:
    payload = {
        "id": po.id,
        "po_number": po.po_number,
        "vendor_id": po.vendor_id,
        "vendor_code": po.vendor.code,
        "vendor_name": po.vendor.name,
        "po_date": day(po.po_date),
        "valid_until": day(po.valid_until),
        "status": po.status,
        "currency": po.currency,
        "approved_amount": money(po.approved_amount),
        "consumed_amount": money(po.consumed_amount),
        "remaining_amount": money(po.approved_amount - po.consumed_amount),
        "tax_rate_pct": quantity(po.tax_rate_pct),
        "tolerance_pct": quantity(po.tolerance_pct),
        "department": po.department,
        "description": po.description,
        "is_demo": po.is_demo,
        "line_count": len(po.line_items),
    }
    if with_lines:
        payload["line_items"] = [po_line_view(line) for line in po.line_items]
    return payload


def po_comparison(invoice: Invoice) -> dict[str, Any] | None:
    """Invoice lines beside the PO lines they matched, for the detail page."""
    po = invoice.purchase_order
    if po is None:
        return None
    data = ExtractedInvoice.model_validate(invoice.extraction) if invoice.extraction else None
    by_number = {line.line_no: line for line in (data.line_items if data else [])}
    rows, matched_ids = [], set()
    for line in invoice.line_items:
        po_line = line.po_line
        variance_pct = None
        net_price = None
        if po_line is not None:
            matched_ids.add(po_line.id)
            extracted = by_number.get(line.line_no)
            if extracted is not None and data is not None:
                net_price = net_unit_price(extracted, data, po.tax_rate_pct)
            if net_price is not None and po_line.unit_price:
                variance_pct = pct((net_price - po_line.unit_price) / po_line.unit_price * 100)
        over = variance_pct is not None and abs(variance_pct) > po.tolerance_pct
        rows.append({
            "line_no": line.line_no,
            "description": line.description,
            "sku": line.sku,
            "quantity": quantity(line.quantity),
            "unit_price": money(line.unit_price),
            "net_unit_price": money(net_price),
            "line_total": money(line.line_total),
            "match_status": line.match_status,
            "match_score": line.match_score,
            "price_variance_pct": None if variance_pct is None else str(variance_pct),
            "price_over_tolerance": over,
            "po_line": po_line_view(po_line) if po_line else None,
        })
    return {
        "po": po_view(po),
        "lines": rows,
        "unbilled_po_lines": [po_line_view(line) for line in po.line_items if line.id not in matched_ids],
    }


def event_view(event: ProcessingEvent) -> dict[str, Any]:
    return {
        "seq": event.seq,
        "stage": event.stage,
        "status": event.status,
        "message": event.message,
        "data": event.data,
        "duration_ms": event.duration_ms,
        "created_at": stamp(event.created_at),
    }


def run_state(run: ProcessingRun) -> dict[str, Any]:
    """Rebuilds the full picture of a run from its stored events, so a browser refresh
    loses nothing."""
    stages: dict[str, dict[str, Any]] = {}
    for key, label in STAGES:
        rerun_skipped = run.kind == "revalidation" and key in {s for s, _ in STAGES[:4]}
        stages[key] = {
            "key": key, "label": label, "status": "not_rerun" if rerun_skipped else "waiting",
            "started_at": None, "finished_at": None, "duration_ms": None, "message": None, "data": None,
        }
    for stage in stages.values():
        stage["activity"] = []
    for event in run.events:
        stage = stages.setdefault(event.stage, {
            "key": event.stage, "label": event.stage, "status": "waiting", "started_at": None,
            "finished_at": None, "duration_ms": None, "message": None, "data": None, "activity": [],
        })
        if event.status == "progress":
            # A step inside a stage, such as a model being asked. The stage stays as it was.
            stage["activity"].append({"message": event.message, "data": event.data, "at": stamp(event.created_at)})
            continue
        stage["status"] = event.status
        stage["message"] = event.message
        if event.status == "running":
            stage["started_at"] = stamp(event.created_at)
        else:
            stage["finished_at"] = stamp(event.created_at)
            stage["duration_ms"] = event.duration_ms
            stage["data"] = event.data
            stage["started_at"] = stage["started_at"] or stamp(event.created_at)
    return {
        "id": run.id,
        "invoice_id": run.invoice_id,
        "kind": run.kind,
        "status": run.status,
        "current_stage": run.current_stage,
        "started_at": stamp(run.started_at),
        "finished_at": stamp(run.finished_at),
        "error": run.error,
        "stages": list(stages.values()),
        "events": [event_view(event) for event in run.events],
        "last_seq": run.events[-1].seq if run.events else 0,
    }
