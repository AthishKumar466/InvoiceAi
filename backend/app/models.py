"""SQLAlchemy models. Money and quantities use ScaledDecimal, never floats."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, ScaledDecimal, UTCDateTime, utcnow


def new_id() -> str:
    return uuid.uuid4().hex


Money = ScaledDecimal(4)
Quantity = ScaledDecimal(4)
Percent = ScaledDecimal(4)


class SchemaInfo(Base):
    """One row recording the schema version, so an outdated database is recognised."""

    __tablename__ = "schema_info"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer)


class ProcurementDataset(Base):
    """One company's procurement data: its vendor master, POs and PO lines.

    Every invoice is checked against exactly one dataset, recorded on the invoice, so a
    decision can always be traced to the data it was made with. The demo dataset ships
    with the app; others come from uploaded spreadsheets.
    """

    __tablename__ = "procurement_datasets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str | None] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(16), default="upload")
    file_name: Mapped[str | None] = mapped_column(String(255))
    file_sha256: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    __table_args__ = (
        CheckConstraint("source in ('demo','upload')", name="ck_dataset_source"),
    )


class Vendor(Base):
    __tablename__ = "vendors"

    # Internal key. The demo dataset keeps the codes as keys; uploaded datasets prefix
    # them, because two companies may both have a vendor called VEN-001.
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # The vendor ID as the company knows it, shown everywhere in the interface.
    code: Mapped[str] = mapped_column(String(40))
    dataset_id: Mapped[int] = mapped_column(ForeignKey("procurement_datasets.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    name_normalized: Mapped[str] = mapped_column(String(200), index=True)
    tax_id: Mapped[str | None] = mapped_column(String(32))
    address: Mapped[str] = mapped_column(String(300), default="")
    country: Mapped[str] = mapped_column(String(2))
    allowed_currencies: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="approved")
    status_reason: Mapped[str | None] = mapped_column(String(300))
    payment_terms_days: Mapped[int] = mapped_column(Integer, default=30)
    contact_email: Mapped[str | None] = mapped_column(String(200))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    purchase_orders: Mapped[list["PurchaseOrder"]] = relationship(back_populates="vendor")

    __table_args__ = (
        CheckConstraint("status in ('approved','pending','blocked')", name="ck_vendor_status"),
        UniqueConstraint("dataset_id", "code", name="uq_vendor_code"),
        UniqueConstraint("dataset_id", "tax_id", name="uq_vendor_tax_id"),
    )


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("procurement_datasets.id"), index=True)
    po_number: Mapped[str] = mapped_column(String(40))
    po_number_normalized: Mapped[str] = mapped_column(String(40), index=True)
    vendor_id: Mapped[str] = mapped_column(ForeignKey("vendors.id"), index=True)
    po_date: Mapped[date] = mapped_column(Date)
    valid_until: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="approved")
    currency: Mapped[str] = mapped_column(String(3))
    # Pre-tax value. Tax is computed from tax_rate_pct at invoice time.
    approved_amount: Mapped[Decimal] = mapped_column(Money)
    tax_rate_pct: Mapped[Decimal] = mapped_column(Percent, default=Decimal("0"))
    tolerance_pct: Mapped[Decimal] = mapped_column(Percent, default=Decimal("2"))
    consumed_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    department: Mapped[str | None] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(String(300))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    vendor: Mapped[Vendor] = relationship(back_populates="purchase_orders")
    line_items: Mapped[list["POLineItem"]] = relationship(
        back_populates="purchase_order",
        cascade="all, delete-orphan",
        order_by="POLineItem.line_no",
    )

    __table_args__ = (
        CheckConstraint(
            "status in ('approved','pending_approval','closed','cancelled')",
            name="ck_po_status",
        ),
        UniqueConstraint("dataset_id", "po_number", name="uq_po_number"),
    )


class POLineItem(Base):
    __tablename__ = "po_line_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    po_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"), index=True)
    line_no: Mapped[int] = mapped_column(Integer)
    sku: Mapped[str | None] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(300))
    unit: Mapped[str | None] = mapped_column(String(20))
    quantity: Mapped[Decimal] = mapped_column(Quantity)
    unit_price: Mapped[Decimal] = mapped_column(Money)
    line_total: Mapped[Decimal] = mapped_column(Money)
    consumed_quantity: Mapped[Decimal] = mapped_column(Quantity, default=Decimal("0"))
    consumed_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))

    purchase_order: Mapped[PurchaseOrder] = relationship(back_populates="line_items")

    __table_args__ = (UniqueConstraint("po_id", "line_no", name="uq_po_line"),)


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    file_name: Mapped[str] = mapped_column(String(255))
    file_sha256: Mapped[str] = mapped_column(String(64), index=True)
    file_size: Mapped[int] = mapped_column(BigInteger)
    storage_key: Mapped[str] = mapped_column(String(300))
    page_count: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(16), default="upload", index=True)
    # The procurement data this invoice is checked against. Fixed at upload.
    dataset_id: Mapped[int] = mapped_column(ForeignKey("procurement_datasets.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="RECEIVED", index=True)
    # Set when a correction has cleared every rule and a person must still confirm.
    review_state: Mapped[str | None] = mapped_column(String(30))

    vendor_name_raw: Mapped[str | None] = mapped_column(String(300))
    vendor_tax_id_raw: Mapped[str | None] = mapped_column(String(64))
    vendor_id: Mapped[str | None] = mapped_column(ForeignKey("vendors.id"), index=True)
    invoice_number: Mapped[str | None] = mapped_column(String(100), index=True)
    invoice_number_normalized: Mapped[str | None] = mapped_column(String(100), index=True)
    invoice_date: Mapped[date | None] = mapped_column(Date, index=True)
    due_date: Mapped[date | None] = mapped_column(Date)
    po_reference: Mapped[str | None] = mapped_column(String(100))
    po_id: Mapped[int | None] = mapped_column(ForeignKey("purchase_orders.id"), index=True)
    currency: Mapped[str | None] = mapped_column(String(3))
    subtotal: Mapped[Decimal | None] = mapped_column(Money)
    tax_amount: Mapped[Decimal | None] = mapped_column(Money)
    total_amount: Mapped[Decimal | None] = mapped_column(Money)

    extraction_method: Mapped[str | None] = mapped_column(String(20))
    extraction_source: Mapped[str | None] = mapped_column(String(20))
    extraction_model: Mapped[str | None] = mapped_column(String(60))
    evidence_score: Mapped[int | None] = mapped_column(Integer)
    extraction: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    evidence: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    content_fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)
    normalized_text: Mapped[str | None] = mapped_column(Text)

    submitted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    processing_ms: Mapped[int | None] = mapped_column(Integer)

    vendor: Mapped[Vendor | None] = relationship()
    purchase_order: Mapped[PurchaseOrder | None] = relationship()
    dataset: Mapped[ProcurementDataset] = relationship()
    line_items: Mapped[list["InvoiceLineItem"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="InvoiceLineItem.line_no",
    )
    runs: Mapped[list["ProcessingRun"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="ProcessingRun.started_at",
    )

    __table_args__ = (
        CheckConstraint(
            "status in ('RECEIVED','PROCESSING','APPROVED','NEEDS_REVIEW','REJECTED','FAILED')",
            name="ck_invoice_status",
        ),
        CheckConstraint("source in ('seed','upload')", name="ck_invoice_source"),
    )


class InvoiceLineItem(Base):
    __tablename__ = "invoice_line_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    line_no: Mapped[int] = mapped_column(Integer)
    sku: Mapped[str | None] = mapped_column(String(60))
    description: Mapped[str | None] = mapped_column(String(400))
    quantity: Mapped[Decimal | None] = mapped_column(Quantity)
    unit_price: Mapped[Decimal | None] = mapped_column(Money)
    line_total: Mapped[Decimal | None] = mapped_column(Money)
    po_line_id: Mapped[int | None] = mapped_column(ForeignKey("po_line_items.id"))
    match_status: Mapped[str | None] = mapped_column(String(20))
    match_score: Mapped[int | None] = mapped_column(Integer)

    invoice: Mapped[Invoice] = relationship(back_populates="line_items")
    po_line: Mapped[POLineItem | None] = relationship()


class ProcessingRun(Base):
    __tablename__ = "processing_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="initial")
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    current_stage: Mapped[str | None] = mapped_column(String(40))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    error: Mapped[str | None] = mapped_column(String(500))

    invoice: Mapped[Invoice] = relationship(back_populates="runs")
    events: Mapped[list["ProcessingEvent"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="ProcessingEvent.seq",
    )

    __table_args__ = (
        CheckConstraint(
            "status in ('queued','running','completed','failed','interrupted')",
            name="ck_run_status",
        ),
        CheckConstraint(
            "kind in ('initial','reprocess','revalidation')", name="ck_run_kind"
        ),
    )


class ProcessingEvent(Base):
    __tablename__ = "processing_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("processing_runs.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    stage: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(16))
    message: Mapped[str] = mapped_column(String(500), default="")
    data: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    run: Mapped[ProcessingRun] = relationship(back_populates="events")

    __table_args__ = (UniqueConstraint("run_id", "seq", name="uq_event_seq"),)


class ValidationResult(Base):
    __tablename__ = "validation_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("processing_runs.id"), index=True)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    rule_code: Mapped[str] = mapped_column(String(16), index=True)
    rule_name: Mapped[str] = mapped_column(String(120))
    stage: Mapped[str] = mapped_column(String(40))
    outcome: Mapped[str] = mapped_column(String(12))
    message: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    calculation: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    __table_args__ = (
        CheckConstraint(
            "outcome in ('pass','info','review','reject','skipped')",
            name="ck_validation_outcome",
        ),
    )


class Decision(Base):
    __tablename__ = "decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("processing_runs.id"))
    outcome: Mapped[str] = mapped_column(String(20))
    # What the rules alone would conclude. Differs from outcome after a correction.
    recommended_outcome: Mapped[str | None] = mapped_column(String(20))
    summary: Mapped[str] = mapped_column(Text)
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    rules_executed: Mapped[int] = mapped_column(Integer, default=0)
    calculations: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    decided_by: Mapped[str] = mapped_column(String(120), default="system")
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    __table_args__ = (
        CheckConstraint(
            "outcome in ('APPROVED','NEEDS_REVIEW','REJECTED')", name="ck_decision_outcome"
        ),
    )


class ReviewAction(Base):
    __tablename__ = "review_actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    action: Mapped[str] = mapped_column(String(20))
    reviewer: Mapped[str] = mapped_column(String(120))
    field: Mapped[str | None] = mapped_column(String(60))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    is_override: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AuditEvent(Base):
    """Append-only. Updates and deletes are refused below, and each row is chained
    to the previous row's hash, so any later edit to history is detectable."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[str | None] = mapped_column(String(32), index=True)
    event_type: Mapped[str] = mapped_column(String(40), index=True)
    actor: Mapped[str] = mapped_column(String(120), default="system")
    summary: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    prev_hash: Mapped[str] = mapped_column(String(64), default="")
    entry_hash: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


@event.listens_for(AuditEvent, "before_update")
def _refuse_audit_update(_mapper, _connection, target):
    raise PermissionError("Audit events are append-only and cannot be changed")


@event.listens_for(AuditEvent, "before_delete")
def _refuse_audit_delete(_mapper, _connection, target):
    raise PermissionError("Audit events are append-only and cannot be deleted")


class InvoiceException(Base):
    __tablename__ = "invoice_exceptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    exception_type: Mapped[str] = mapped_column(String(40), index=True)
    severity: Mapped[str] = mapped_column(String(12))
    rule_code: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="open", index=True)
    resolved_by: Mapped[str | None] = mapped_column(String(120))
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    resolution: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    invoice: Mapped[Invoice] = relationship()


class POAllocation(Base):
    """Ledger of what each approved invoice consumed from a PO."""

    __tablename__ = "po_allocations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    po_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"), index=True)
    po_line_id: Mapped[int | None] = mapped_column(ForeignKey("po_line_items.id"))
    quantity: Mapped[Decimal] = mapped_column(Quantity, default=Decimal("0"))
    amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    status: Mapped[str] = mapped_column(String(12), default="committed")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    invoice: Mapped[Invoice] = relationship()

    __table_args__ = (
        CheckConstraint("status in ('committed','released')", name="ck_alloc_status"),
    )


class ExtractionCache(Base):
    __tablename__ = "extraction_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_sha256: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    __table_args__ = (
        UniqueConstraint("file_sha256", "provider", "model", name="uq_extraction_cache"),
    )


class StoredDocument(Base):
    """An uploaded PDF, when documents are kept in the database (STORAGE_BACKEND=database).

    Keyed by content hash, so the same file is stored once however often it is uploaded.
    For a demo-sized volume this keeps every byte in the one managed database, with nothing
    else to configure. A larger system would use object storage.
    """

    __tablename__ = "documents"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    size: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ApiUsage(Base):
    __tablename__ = "api_usage"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    provider: Mapped[str] = mapped_column(String(20), primary_key=True)
    calls: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    last_status: Mapped[str | None] = mapped_column(String(60))
    last_call_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


Index("ix_invoice_vendor_number", Invoice.vendor_id, Invoice.invoice_number_normalized)
