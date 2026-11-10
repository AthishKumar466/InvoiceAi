"""Human review and the audit trail."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text

from app import audit, db
from app.models import AuditEvent, Decision, InvoiceException, PurchaseOrder, ReviewAction
from app.pipeline.runner import run_revalidation
from app.review import ReviewError, add_comment, apply_corrections, resolve_exception, submit_review
from .conftest import invoice_of, process, rules_of


def s():
    return db.get_session_factory()()


def correct(invoice_id, reviewer="Asha Rao", comment=None, line_items=None, **fields):
    session = s()
    try:
        run = apply_corrections(session, invoice_id, fields=fields, line_items=line_items or [],
                                reviewer=reviewer, comment=comment)
        run_id = run.id
    finally:
        session.close()
    run_revalidation(invoice_id, run_id)
    return run_id


def review(invoice_id, action, comment="Checked with the vendor", override=False, reviewer="Asha Rao"):
    session = s()
    try:
        return submit_review(session, invoice_id, action=action, reviewer=reviewer, comment=comment, override=override)
    finally:
        session.close()


def audit_types(invoice_id):
    session = s()
    try:
        return [row.event_type for row in session.scalars(
            select(AuditEvent).where(AuditEvent.invoice_id == invoice_id).order_by(AuditEvent.id))]
    finally:
        session.close()


def test_correction_clears_the_rule_but_never_approves_by_itself(procurement):
    invoice_id = process("D06")
    assert invoice_of(invoice_id).status == "NEEDS_REVIEW"
    correct(invoice_id, invoice_number="EFM/BLR/1056")

    invoice = invoice_of(invoice_id)
    assert invoice.invoice_number == "EFM/BLR/1056"
    assert rules_of(invoice_id)["EXT-001"] == "pass"
    assert invoice.status == "NEEDS_REVIEW", "a correction must never approve silently"
    assert invoice.review_state == "ready_for_approval"

    session = s()
    current = session.scalar(select(Decision).where(Decision.invoice_id == invoice_id, Decision.is_current.is_(True)))
    session.close()
    assert current.outcome == "NEEDS_REVIEW" and current.recommended_outcome == "APPROVED"
    assert "still needs a reviewer" in current.summary


def test_full_review_flow_records_who_did_what(procurement):
    invoice_id = process("D06")
    correct(invoice_id, invoice_number="EFM/BLR/1056", comment="Read from the vendor copy")
    review(invoice_id, "approve", "Number confirmed by phone")

    assert invoice_of(invoice_id).status == "APPROVED"
    session = s()
    actions = list(session.scalars(select(ReviewAction).where(ReviewAction.invoice_id == invoice_id).order_by(ReviewAction.id)))
    decision = session.scalar(select(Decision).where(Decision.invoice_id == invoice_id, Decision.is_current.is_(True)))
    po = session.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == "PO-2026-0205"))
    open_items = list(session.scalars(select(InvoiceException).where(
        InvoiceException.invoice_id == invoice_id, InvoiceException.status == "open")))
    session.close()

    assert actions[0].action == "correction" and actions[0].field == "invoice_number"
    assert actions[0].old_value is None and actions[0].new_value == "EFM/BLR/1056"
    assert actions[1].action == "approve" and actions[1].reviewer == "Asha Rao"
    assert decision.decided_by == "Asha Rao" and decision.outcome == "APPROVED"
    assert po.consumed_amount == po.approved_amount
    assert open_items == []
    types = audit_types(invoice_id)
    assert "review.correction" in types and "validation.rerun" in types and "review.approved" in types


def test_correction_can_reveal_a_new_problem(procurement):
    """Corrections run the rules again, so they can make things worse as well as better."""
    process("D08")
    invoice_id = process("D06")
    correct(invoice_id, vendor_tax_id="27DEMOZ0000Z1Z0", invoice_number="EFM/BLR/1056")
    assert rules_of(invoice_id)["VEN-001"] == "review"
    assert invoice_of(invoice_id).review_state == "needs_attention"


def test_correcting_a_line_price_reruns_financial_checks(procurement):
    invoice_id = process("D04")
    assert rules_of(invoice_id)["FIN-005"] == "review"
    correct(invoice_id, line_items=[{"line_no": 1, "unit_price": "68500.00", "line_total": "685000.00"}],
            subtotal="757000.00", tax_total="136260.00", total="893260.00")
    results = rules_of(invoice_id)
    assert results["FIN-005"] == "pass" and results["FIN-008"] == "pass"
    assert invoice_of(invoice_id).review_state == "ready_for_approval"


def test_correcting_to_an_existing_number_recommends_rejection_but_waits_for_a_person(procurement):
    first = process("D01")
    invoice_id = process("D06")
    existing = invoice_of(first)
    correct(invoice_id, invoice_number=existing.invoice_number, vendor_name=existing.vendor_name_raw,
            vendor_tax_id="27DEMOA0001A1Z5", invoice_date=str(existing.invoice_date),
            total=str(existing.total_amount), subtotal=str(existing.subtotal), tax_total=str(existing.tax_amount),
            po_reference="PO-2026-0201")
    invoice = invoice_of(invoice_id)
    assert invoice.status == "NEEDS_REVIEW" and invoice.review_state == "recommend_reject"
    with pytest.raises(ReviewError) as error:
        review(invoice_id, "approve", override=True)
    assert error.value.status_code == 409
    review(invoice_id, "reject", "Confirmed as a duplicate")
    assert invoice_of(invoice_id).status == "REJECTED"


def test_approving_over_flags_needs_an_explicit_override(procurement):
    invoice_id = process("D04")
    with pytest.raises(ReviewError) as error:
        review(invoice_id, "approve")
    assert error.value.status_code == 422 and "override" in error.value.message

    review(invoice_id, "approve", "Price rise agreed with procurement", override=True)
    assert invoice_of(invoice_id).status == "APPROVED"
    assert "review.override" in audit_types(invoice_id)
    session = s()
    action = session.scalar(select(ReviewAction).where(ReviewAction.invoice_id == invoice_id, ReviewAction.action == "approve"))
    session.close()
    assert action.is_override


def test_a_decision_always_needs_a_reason(procurement):
    invoice_id = process("D04")
    for action in ("approve", "reject"):
        with pytest.raises(ReviewError) as error:
            review(invoice_id, action, comment="   ", override=True)
        assert error.value.status_code == 422


def test_overbilling_cannot_be_overridden(procurement):
    process("D08")
    process("D09")
    invoice_id = process("D10")
    with pytest.raises(ReviewError) as error:
        review(invoice_id, "approve", "Please just pay it", override=True)
    assert error.value.status_code == 409
    assert "does not have enough" in error.value.message
    assert invoice_of(invoice_id).status == "NEEDS_REVIEW"


def test_invoice_without_a_po_cannot_be_approved(procurement):
    invoice_id = process("D04")
    correct(invoice_id, po_reference="PO-9999-0001")
    with pytest.raises(ReviewError) as error:
        review(invoice_id, "approve", override=True)
    assert error.value.status_code == 409 and "purchase order" in error.value.message


def test_decided_invoices_cannot_be_changed(procurement):
    invoice_id = process("D01")
    session = s()
    with pytest.raises(ReviewError) as error:
        apply_corrections(session, invoice_id, fields={"invoice_number": "X"}, line_items=[], reviewer="A", comment=None)
    session.close()
    assert error.value.status_code == 409


def test_unknown_or_invalid_corrections_are_refused(procurement):
    invoice_id = process("D04")
    session = s()
    for fields, message in [({"status": "APPROVED"}, "cannot be corrected"),
                            ({"invoice_date": "tomorrow"}, "YYYY-MM-DD"),
                            ({"total": "lots"}, "must be a number"),
                            ({"total": "-5"}, "positive"),
                            ({"currency": "RUPEES"}, "three letter"),
                            ({}, "Nothing was changed")]:
        with pytest.raises(ReviewError) as error:
            apply_corrections(session, invoice_id, fields=fields, line_items=[], reviewer="A", comment=None)
        assert message in error.value.message
    session.close()


def test_resolving_an_exception_needs_a_note_and_is_recorded(procurement):
    invoice_id = process("D03")
    session = s()
    item = session.scalar(select(InvoiceException).where(InvoiceException.invoice_id == invoice_id))
    with pytest.raises(ReviewError):
        resolve_exception(session, item.id, reviewer="Asha Rao", note=" ")
    resolved = resolve_exception(session, item.id, reviewer="Asha Rao", note="Discussed with buyer")
    assert resolved.status == "resolved" and resolved.resolved_by == "Asha Rao"
    session.close()
    assert "exception.resolved" in audit_types(invoice_id)


def test_audit_events_cannot_be_changed_or_deleted(procurement):
    process("D01")
    session = s()
    event = session.scalar(select(AuditEvent).limit(1))
    event.summary = "changed"
    with pytest.raises(PermissionError):
        session.commit()
    session.rollback()
    event = session.scalar(select(AuditEvent).limit(1))
    session.delete(event)
    with pytest.raises(PermissionError):
        session.commit()
    session.rollback()
    session.close()


def test_hash_chain_verifies_and_detects_tampering(procurement):
    process("D01")
    assert audit.verify_chain()["valid"]
    # Going around the ORM guard, as someone editing the database directly would.
    with db.get_engine().begin() as connection:
        connection.execute(text("update audit_events set summary = 'history rewritten' where id = 3"))
    result = audit.verify_chain()
    assert not result["valid"] and result["broken_at"] == 3


def test_audit_trail_covers_the_whole_journey(procurement):
    invoice_id = process("D01")
    assert audit_types(invoice_id) == [
        "invoice.uploaded", "extraction.completed", "vendor.verified", "po.matched",
        "duplicate.checked", "validation.completed", "decision.made",
    ]


def test_comments_are_recorded(procurement):
    invoice_id = process("D03")
    session = s()
    add_comment(session, invoice_id, reviewer="Asha Rao", comment="Waiting for the buyer")
    session.close()
    assert "review.comment" in audit_types(invoice_id)
