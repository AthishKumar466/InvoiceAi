"""Human review: corrections, comments, and final approve or reject.

Two guarantees matter here. A correction never approves anything by itself: it re-runs
the rules and the invoice waits for a person. And some outcomes cannot be overridden:
a confirmed duplicate, a blocked vendor, or more than a PO allows.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import audit
from .db import utcnow
from .extraction.normalize import normalize_identifier
from .extraction.schema import ExtractedInvoice, FieldEvidence
from .models import (
    Decision,
    Invoice,
    InvoiceException,
    ProcessingRun,
    ReviewAction,
    ValidationResult,
)
from .rules.allocation import AllocationConflict, commit_allocation
from .rules.financial import validate_financials
from .rules.po_match import match_purchase_order

TEXT_FIELDS = {"vendor_name", "vendor_tax_id", "invoice_number", "po_reference"}
DATE_FIELDS = {"invoice_date", "due_date"}
MONEY_FIELDS = {"subtotal", "tax_total", "total"}
EDITABLE_FIELDS = TEXT_FIELDS | DATE_FIELDS | MONEY_FIELDS | {"currency"}
LINE_NUMBER_FIELDS = {"quantity", "unit_price", "line_total"}
LINE_TEXT_FIELDS = {"description", "sku"}


class ReviewError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _parse(field: str, value: Any):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if field in DATE_FIELDS:
        try:
            return date.fromisoformat(str(value))
        except ValueError:
            raise ReviewError(422, f"{field} must be a date in the format YYYY-MM-DD.") from None
    if field in MONEY_FIELDS or field in LINE_NUMBER_FIELDS:
        try:
            amount = Decimal(str(value).replace(",", ""))
        except InvalidOperation:
            raise ReviewError(422, f"{field} must be a number.") from None
        if not amount.is_finite() or amount < 0:
            raise ReviewError(422, f"{field} must be a positive number.")
        return amount
    if field == "currency":
        code = str(value).strip().upper()
        if len(code) != 3 or not code.isalpha():
            raise ReviewError(422, "currency must be a three letter code such as INR.")
        return code
    return str(value).strip()


def _text(value: Any) -> str | None:
    return None if value is None else str(value)


def _require_reviewable(session: Session, invoice: Invoice | None) -> Invoice:
    if invoice is None:
        raise ReviewError(404, "Invoice not found.")
    if invoice.status != "NEEDS_REVIEW":
        raise ReviewError(409, f"Only invoices awaiting review can be changed. This one is {invoice.status}.")
    active = session.scalar(
        select(ProcessingRun).where(
            ProcessingRun.invoice_id == invoice.id, ProcessingRun.status.in_(("queued", "running"))
        )
    )
    if active is not None:
        raise ReviewError(409, "This invoice is being processed. Please wait for it to finish.")
    return invoice


def apply_corrections(
    session: Session, invoice_id: str, *, fields: dict[str, Any], line_items: list[dict[str, Any]],
    reviewer: str, comment: str | None,
) -> ProcessingRun:
    """Records each change and queues re-validation. Returns the new run."""
    invoice = _require_reviewable(session, session.get(Invoice, invoice_id))
    unknown = set(fields) - EDITABLE_FIELDS
    if unknown:
        raise ReviewError(422, f"These fields cannot be corrected: {', '.join(sorted(unknown))}.")

    data = ExtractedInvoice.model_validate(invoice.extraction)
    evidence = dict((invoice.evidence or {}).get("fields", {}))
    changes: list[tuple[str, Any, Any]] = []

    for field, raw in fields.items():
        new = _parse(field, raw)
        old = getattr(data, field)
        if new == old:
            continue
        setattr(data, field, new)
        changes.append((field, old, new))
        previous = evidence.get(field, {})
        evidence[field] = FieldEvidence(
            status="corrected" if new is not None else "missing",
            page=previous.get("page"), bbox=previous.get("bbox"), matched_text=_text(new),
        ).model_dump()

    lines = {line.line_no: line for line in data.line_items}
    rows = {row.line_no: row for row in invoice.line_items}
    for item in line_items:
        line_no = item.get("line_no")
        line = lines.get(line_no)
        if line is None:
            raise ReviewError(422, f"There is no line {line_no} on this invoice.")
        for field, raw in item.items():
            if field == "line_no":
                continue
            if field not in LINE_NUMBER_FIELDS | LINE_TEXT_FIELDS:
                raise ReviewError(422, f"Line field {field} cannot be corrected.")
            new = _parse(field, raw)
            old = getattr(line, field)
            if new == old:
                continue
            setattr(line, field, new)
            setattr(rows[line_no], field, new)
            changes.append((f"line {line_no} {field}", old, new))
            key = f"line_items.{line_no}"
            previous = evidence.get(key, {})
            evidence[key] = FieldEvidence(
                status="corrected", page=previous.get("page"), bbox=previous.get("bbox")
            ).model_dump()

    if not changes:
        raise ReviewError(422, "Nothing was changed.")
    corrected = {field for field, _, _ in changes}
    data.uncertain_fields = [field for field in data.uncertain_fields if field not in corrected]

    invoice.extraction = data.model_dump(mode="json")
    invoice.evidence = {**(invoice.evidence or {}), "fields": evidence}
    invoice.vendor_name_raw = data.vendor_name
    invoice.vendor_tax_id_raw = data.vendor_tax_id
    invoice.invoice_number = data.invoice_number
    invoice.invoice_number_normalized = normalize_identifier(data.invoice_number) or None
    invoice.invoice_date = data.invoice_date
    invoice.due_date = data.due_date
    invoice.po_reference = data.po_reference
    invoice.currency = data.currency
    invoice.subtotal = data.subtotal
    invoice.tax_amount = data.tax_total
    invoice.total_amount = data.total

    for field, old, new in changes:
        session.add(ReviewAction(
            invoice_id=invoice.id, action="correction", reviewer=reviewer, field=field,
            old_value=_text(old), new_value=_text(new), comment=comment,
        ))
    run = ProcessingRun(invoice_id=invoice.id, kind="revalidation", status="queued")
    session.add(run)
    session.commit()

    for field, old, new in changes:
        audit.record(
            "review.correction", f"{reviewer} changed {field.replace('_', ' ')} from "
            f"{_text(old) or 'empty'} to {_text(new) or 'empty'}.",
            invoice_id=invoice.id, actor=reviewer,
            detail={"field": field, "old": _text(old), "new": _text(new), "comment": comment},
        )
    return run


def add_comment(session: Session, invoice_id: str, *, reviewer: str, comment: str) -> None:
    invoice = session.get(Invoice, invoice_id)
    if invoice is None:
        raise ReviewError(404, "Invoice not found.")
    session.add(ReviewAction(invoice_id=invoice.id, action="comment", reviewer=reviewer, comment=comment))
    session.commit()
    audit.record("review.comment", f"{reviewer} commented: {comment}", invoice_id=invoice.id, actor=reviewer)


def _current_decision(session: Session, invoice_id: str) -> Decision | None:
    return session.scalar(
        select(Decision).where(Decision.invoice_id == invoice_id, Decision.is_current.is_(True))
    )


def _latest_rules(session: Session, decision: Decision | None) -> list[ValidationResult]:
    if decision is None or decision.run_id is None:
        return []
    return list(session.scalars(select(ValidationResult).where(ValidationResult.run_id == decision.run_id)))


def _close_exceptions(session: Session, invoice_id: str, reviewer: str, note: str) -> None:
    session.execute(
        update(InvoiceException)
        .where(InvoiceException.invoice_id == invoice_id, InvoiceException.status == "open")
        .values(status="resolved", resolved_by=reviewer, resolved_at=utcnow(), resolution=note)
    )


def _record_human_decision(
    session: Session, invoice: Invoice, previous: Decision | None, outcome: str, reviewer: str,
    comment: str, summary: str,
) -> Decision:
    session.execute(
        update(Decision).where(Decision.invoice_id == invoice.id, Decision.is_current.is_(True))
        .values(is_current=False)
    )
    decision = Decision(
        invoice_id=invoice.id, run_id=None, outcome=outcome,
        recommended_outcome=previous.recommended_outcome if previous else None, summary=summary,
        reasons=[{"code": "HUMAN", "name": "Reviewer decision", "stage": "decision",
                  "outcome": "pass" if outcome == "APPROVED" else "reject", "message": comment}],
        rules_executed=previous.rules_executed if previous else 0,
        calculations=previous.calculations if previous else None, decided_by=reviewer,
    )
    session.add(decision)
    invoice.status = outcome
    invoice.review_state = None
    invoice.decided_at = utcnow()
    return decision


def submit_review(
    session: Session, invoice_id: str, *, action: str, reviewer: str, comment: str | None, override: bool,
) -> Decision:
    invoice = _require_reviewable(session, session.get(Invoice, invoice_id))
    note = (comment or "").strip()
    if not note:
        raise ReviewError(422, "Please add a comment explaining this decision.")
    previous = _current_decision(session, invoice.id)

    if action == "reject":
        decision = _record_human_decision(
            session, invoice, previous, "REJECTED", reviewer, note, f"Rejected by {reviewer}: {note}"
        )
        _close_exceptions(session, invoice.id, reviewer, note)
        session.add(ReviewAction(invoice_id=invoice.id, action="reject", reviewer=reviewer, comment=note))
        session.commit()
        audit.record("review.rejected", f"{reviewer} rejected the invoice: {note}",
                     invoice_id=invoice.id, actor=reviewer)
        return decision

    if action != "approve":
        raise ReviewError(422, "The action must be approve or reject.")

    rules = _latest_rules(session, previous)
    hard_stops = [rule for rule in rules if rule.outcome == "reject"]
    if hard_stops:
        raise ReviewError(409, f"This cannot be approved. {hard_stops[0].message}")
    open_issues = [rule for rule in rules if rule.outcome == "review"]
    if open_issues and not override:
        raise ReviewError(
            422, f"{len(open_issues)} check{'s are' if len(open_issues) != 1 else ' is'} still flagged. "
            "Correct the data, or confirm an override with your reason."
        )

    data = ExtractedInvoice.model_validate(invoice.extraction)
    evidence = {name: FieldEvidence.model_validate(item)
                for name, item in (invoice.evidence or {}).get("fields", {}).items()}
    match, _ = match_purchase_order(session, data, invoice.vendor, evidence, invoice.dataset_id)
    if match.po is None:
        raise ReviewError(409, "An invoice cannot be approved without a purchase order. "
                               "Correct the PO reference first.")
    financial = validate_financials(data, match)
    if financial.allocation is None:
        raise ReviewError(409, f"The invoice currency differs from {match.po.po_number}, so it cannot be "
                               "charged against it. Correct the data or reject the invoice.")
    invoice.po_id = match.po.id
    plan = financial.allocation
    try:
        commit_allocation(session, invoice.id, plan)
    except AllocationConflict as conflict:
        session.rollback()
        raise ReviewError(409, f"This cannot be approved. {conflict} The PO would need to be amended.") from conflict

    overridden = bool(open_issues)
    summary = (f"Approved for payment processing by {reviewer}, overriding {len(open_issues)} flagged "
               f"check{'s' if len(open_issues) != 1 else ''}: {note}" if overridden
               else f"Approved for payment processing by {reviewer}: {note}")
    decision = _record_human_decision(session, invoice, previous, "APPROVED", reviewer, note, summary)
    _close_exceptions(session, invoice.id, reviewer, note)
    session.add(ReviewAction(invoice_id=invoice.id, action="approve", reviewer=reviewer, comment=note,
                             is_override=overridden))
    session.commit()
    if overridden:
        audit.record("review.override", f"{reviewer} approved over {len(open_issues)} flagged checks: {note}",
                     invoice_id=invoice.id, actor=reviewer, detail={"rules": [r.rule_code for r in open_issues]})
    audit.record("review.approved", f"{reviewer} approved the invoice for payment processing.",
                 invoice_id=invoice.id, actor=reviewer, detail={"po_number": match.po.po_number, "amount": str(plan.amount)})
    return decision


def resolve_exception(session: Session, exception_id: int, *, reviewer: str, note: str) -> InvoiceException:
    item = session.get(InvoiceException, exception_id)
    if item is None:
        raise ReviewError(404, "Exception not found.")
    if item.status != "open":
        raise ReviewError(409, "This exception is already resolved.")
    if not note.strip():
        raise ReviewError(422, "Please add a note explaining the resolution.")
    item.status, item.resolved_by, item.resolved_at, item.resolution = "resolved", reviewer, utcnow(), note.strip()
    session.commit()
    audit.record("exception.resolved", f"{reviewer} resolved \"{item.title}\": {note.strip()}",
                 invoice_id=item.invoice_id, actor=reviewer, detail={"rule": item.rule_code})
    return item
