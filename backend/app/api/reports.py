"""Audit trail and analytics. Every number is computed from database rows at request
time. Rows are aggregated in Python because month grouping differs between SQLite and
PostgreSQL, and this data volume does not justify database-specific SQL."""
from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..audit import verify_chain
from ..db import get_db
from ..models import AuditEvent, Invoice, InvoiceException, ProcurementDataset
from . import serializers as views
from .datasets import current_dataset
from .exceptions import TYPE_LABELS
from .system import seeding

router = APIRouter(prefix="/api", tags=["reports"])

SCOPE = Query("all", pattern="^(all|seed|live)$")
DECIDED = ("APPROVED", "NEEDS_REVIEW", "REJECTED")


def _invoices(db: Session, scope: str, dataset: ProcurementDataset) -> list[Invoice]:
    query = select(Invoice).where(Invoice.dataset_id == dataset.id).options(
        joinedload(Invoice.vendor), joinedload(Invoice.purchase_order)
    )
    if scope == "seed":
        query = query.where(Invoice.source == "seed")
    elif scope == "live":
        query = query.where(Invoice.source == "upload")
    return list(db.scalars(query.order_by(Invoice.submitted_at.desc())).unique())


def _month(invoice: Invoice) -> str:
    return invoice.submitted_at.strftime("%Y-%m")


def _rate(part: int, whole: int) -> float:
    return round(part / whole * 100, 1) if whole else 0.0


def _value_by_currency(invoices: list[Invoice]) -> list[dict]:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    counts: Counter[str] = Counter()
    for invoice in invoices:
        if invoice.currency and invoice.total_amount is not None:
            totals[invoice.currency] += invoice.total_amount
            counts[invoice.currency] += 1
    rows = [{"currency": code, "amount": views.money(value), "count": counts[code]} for code, value in totals.items()]
    return sorted(rows, key=lambda row: row["count"], reverse=True)


def _monthly(invoices: list[Invoice]) -> list[dict]:
    months: dict[str, Counter] = defaultdict(Counter)
    for invoice in invoices:
        if invoice.status in DECIDED:
            months[_month(invoice)][invoice.status] += 1
    return [{"month": month, "approved": months[month]["APPROVED"], "needs_review": months[month]["NEEDS_REVIEW"],
             "rejected": months[month]["REJECTED"], "total": sum(months[month].values())}
            for month in sorted(months)]


def _vendors(invoices: list[Invoice]) -> list[dict]:
    grouped: dict[str, list[Invoice]] = defaultdict(list)
    for invoice in invoices:
        grouped[views.vendor_label(invoice) or "Unidentified vendor"].append(invoice)
    rows = []
    for name, items in grouped.items():
        flagged = sum(1 for item in items if item.status in ("NEEDS_REVIEW", "REJECTED"))
        rows.append({
            "vendor": name, "verified": any(item.vendor_id for item in items), "invoices": len(items),
            "approved": sum(1 for item in items if item.status == "APPROVED"), "flagged": flagged,
            "flagged_rate": _rate(flagged, len(items)), "value_by_currency": _value_by_currency(items),
        })
    return sorted(rows, key=lambda row: (row["invoices"], row["flagged"]), reverse=True)


def _exceptions_open(db: Session, scope: str, dataset: ProcurementDataset) -> list[dict]:
    query = (select(InvoiceException.exception_type, func.count())
             .join(Invoice, Invoice.id == InvoiceException.invoice_id)
             .where(InvoiceException.status == "open", Invoice.dataset_id == dataset.id)
             .group_by(InvoiceException.exception_type))
    if scope == "seed":
        query = query.where(Invoice.source == "seed")
    elif scope == "live":
        query = query.where(Invoice.source == "upload")
    counts = dict(db.execute(query).all())
    rows = [{"type": key, "label": TYPE_LABELS.get(key, key), "count": count} for key, count in counts.items()]
    return sorted(rows, key=lambda row: row["count"], reverse=True)


@router.get("/analytics/overview")
def overview(scope: str = SCOPE, db: Session = Depends(get_db), dataset: ProcurementDataset = Depends(current_dataset)):
    invoices = _invoices(db, scope, dataset)
    status = Counter(invoice.status for invoice in invoices)
    timed = [invoice.processing_ms for invoice in invoices if invoice.processing_ms is not None]
    all_counts = Counter(db.scalars(select(Invoice.source).where(Invoice.dataset_id == dataset.id)).all())
    decided = sum(status[name] for name in DECIDED)
    return {
        "scope": scope,
        "counts": {"seed": all_counts["seed"], "live": all_counts["upload"]},
        "seeding": seeding.is_set(),
        "totals": {
            "invoices": len(invoices), "approved": status["APPROVED"], "needs_review": status["NEEDS_REVIEW"],
            "rejected": status["REJECTED"], "failed": status["FAILED"],
            "in_progress": status["PROCESSING"] + status["RECEIVED"],
        },
        "approval_rate": _rate(status["APPROVED"], decided),
        "value_by_currency": _value_by_currency(invoices),
        "avg_processing_ms": round(sum(timed) / len(timed)) if timed else None,
        "monthly": _monthly(invoices),
        "vendors": _vendors(invoices)[:6],
        "exceptions": _exceptions_open(db, scope, dataset),
        "dataset": {"id": dataset.id, "name": dataset.name, "source": dataset.source},
        "recent": [views.invoice_summary(invoice) for invoice in invoices[:8]],
    }


@router.get("/analytics/details")
def details(scope: str = SCOPE, db: Session = Depends(get_db), dataset: ProcurementDataset = Depends(current_dataset)):
    invoices = _invoices(db, scope, dataset)
    status = Counter(invoice.status for invoice in invoices)
    decided = sum(status[name] for name in DECIDED)

    timing: dict[str, list[int]] = defaultdict(list)
    for invoice in invoices:
        if invoice.processing_ms is not None and invoice.extraction_method:
            timing[invoice.extraction_method].append(invoice.processing_ms)
    by_method = [{"method": method, "invoices": len(values), "avg_ms": round(sum(values) / len(values)),
                  "max_ms": max(values)} for method, values in sorted(timing.items())]

    monthly_time: dict[str, list[int]] = defaultdict(list)
    for invoice in invoices:
        if invoice.processing_ms is not None:
            monthly_time[_month(invoice)].append(invoice.processing_ms)

    return {
        "scope": scope,
        "rates": {
            "decided": decided, "approval": _rate(status["APPROVED"], decided),
            "review": _rate(status["NEEDS_REVIEW"], decided), "rejection": _rate(status["REJECTED"], decided),
        },
        "monthly": _monthly(invoices),
        "processing_by_method": by_method,
        "processing_by_month": [{"month": month, "avg_ms": round(sum(values) / len(values)), "invoices": len(values)}
                                for month, values in sorted(monthly_time.items())],
        "vendors": _vendors(invoices),
        "exceptions": _exceptions_open(db, scope, dataset),
        "extraction_sources": [{"source": key, "count": value} for key, value in
                               Counter(item.extraction_source for item in invoices if item.extraction_source).most_common()],
    }


@router.get("/audit")
def list_audit(
    db: Session = Depends(get_db), q: str | None = None, event_type: str | None = None,
    actor: str | None = None, invoice_id: str | None = None,
    page: int = Query(1, ge=1), page_size: int = Query(30, ge=1, le=100),
):
    query = select(AuditEvent)
    if q and q.strip():
        query = query.where(AuditEvent.summary.ilike(f"%{q.strip()}%"))
    if event_type:
        query = query.where(AuditEvent.event_type.like(f"{event_type}%"))
    if actor:
        query = query.where(AuditEvent.actor == actor)
    if invoice_id:
        query = query.where(AuditEvent.invoice_id == invoice_id)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = list(db.scalars(query.order_by(AuditEvent.id.desc()).offset((page - 1) * page_size).limit(page_size)))
    labels = {}
    ids = {row.invoice_id for row in rows if row.invoice_id}
    if ids:
        for invoice_key, number, file_name in db.execute(
            select(Invoice.id, Invoice.invoice_number, Invoice.file_name).where(Invoice.id.in_(ids))
        ):
            labels[invoice_key] = number or file_name
    return {
        "items": [{**views.audit_view(row), "invoice_label": labels.get(row.invoice_id)} for row in rows],
        "total": total, "page": page, "page_size": page_size,
        "types": sorted({value.split(".")[0] for value in db.scalars(select(AuditEvent.event_type).distinct())}),
    }


@router.get("/audit/verify")
def verify_audit():
    return verify_chain()
