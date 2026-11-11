"""The scenarios, end to end: real generated PDFs through the real pipeline."""
from __future__ import annotations

from sqlalchemy import select

from app import db
from app.models import Decision, InvoiceException, ProcessingEvent, ProcessingRun, PurchaseOrder
from .conftest import invoice_of, pdf_bytes, process, rules_of


def status(invoice_id):
    return invoice_of(invoice_id).status


def po(number):
    s = db.get_session_factory()()
    try:
        order = s.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == number))
        order.line_items  # load before the session closes
        return order
    finally:
        s.close()


def decision(invoice_id):
    s = db.get_session_factory()()
    try:
        return s.scalar(select(Decision).where(Decision.invoice_id == invoice_id, Decision.is_current.is_(True)))
    finally:
        s.close()


def test_happy_path(procurement):
    invoice_id = process("D01")
    invoice = invoice_of(invoice_id)
    assert invoice.status == "APPROVED"
    assert invoice.extraction_source == "local" and invoice.extraction_method == "text"
    assert invoice.evidence_score == 100
    assert "Approved for payment processing" in decision(invoice_id).summary
    order = po("PO-2026-0201")
    assert order.consumed_amount == order.approved_amount


def test_duplicate_with_new_filename_is_rejected_and_consumes_nothing(procurement):
    process("D01")
    before = po("PO-2026-0201").consumed_amount
    copy = process("D02")
    assert status(copy) == "REJECTED"
    assert rules_of(copy)["DUP-001"] == "reject"
    assert po("PO-2026-0201").consumed_amount == before


def test_the_duplicate_file_is_truly_identical_with_a_different_name(procurement):
    assert pdf_bytes("D01") == pdf_bytes("D02")


def test_reissued_file_with_same_details_is_a_confirmed_duplicate(procurement):
    process("S03")
    reissued = process("S12")
    assert status(reissued) == "REJECTED"
    assert invoice_of(reissued).file_sha256 != invoice_of(process("S03", name="again.pdf")).file_sha256
    assert rules_of(reissued)["DUP-003"] == "reject"


def test_partial_po_match_goes_to_review_and_names_the_line(procurement):
    invoice_id = process("D03")
    assert status(invoice_id) == "NEEDS_REVIEW"
    assert rules_of(invoice_id)["PO-006"] == "review"
    assert "Custom printed sleeves" in decision(invoice_id).summary


def test_price_above_tolerance_goes_to_review(procurement):
    invoice_id = process("D04")
    assert status(invoice_id) == "NEEDS_REVIEW"
    assert rules_of(invoice_id)["FIN-005"] == "review"
    assert "+6.5%" in decision(invoice_id).summary


def test_price_within_tolerance_is_approved_with_a_note(procurement):
    invoice_id = process("D05")
    assert status(invoice_id) == "APPROVED"
    assert rules_of(invoice_id)["FIN-005"] == "info"


def test_scan_with_unreadable_number_goes_to_review_through_ocr(procurement):
    invoice_id = process("D06")
    invoice = invoice_of(invoice_id)
    assert invoice.status == "NEEDS_REVIEW"
    assert invoice.extraction_method == "ocr"
    assert invoice.invoice_number is None and invoice.due_date is None
    assert rules_of(invoice_id)["EXT-001"] == "review"
    s = db.get_session_factory()()
    types = {row.exception_type for row in s.scalars(select(InvoiceException).where(InvoiceException.invoice_id == invoice_id))}
    s.close()
    assert "unreadable_field" in types


def test_clean_scan_is_approved_through_ocr(procurement):
    invoice_id = process("D07")
    invoice = invoice_of(invoice_id)
    assert invoice.status == "APPROVED" and invoice.extraction_method == "ocr"


def test_small_print_scan_with_uncorroborated_number_goes_to_review(procurement):
    process("S07")
    invoice_id = process("S19")
    assert status(invoice_id) == "NEEDS_REVIEW"
    assert rules_of(invoice_id)["EXT-002"] == "review"


def test_split_po_two_shipments_approved_then_overbilling_stopped(procurement):
    first = process("D08")
    second = process("D09")
    assert status(first) == "APPROVED"
    assert status(second) == "APPROVED", "a second invoice on a PO is not a duplicate"
    assert rules_of(second)["DUP-006"] == "info"
    order = po("PO-2026-0207")
    assert order.consumed_amount == order.approved_amount
    assert all(line.consumed_quantity == line.quantity for line in order.line_items)

    third = process("D10")
    assert status(third) == "NEEDS_REVIEW"
    assert rules_of(third)["FIN-006"] == "review"
    assert po("PO-2026-0207").consumed_amount == order.approved_amount


def test_blocked_vendor_is_rejected(procurement):
    assert status(process("S18")) == "REJECTED"


def test_pending_vendor_needs_review(procurement):
    assert status(process("S17")) == "NEEDS_REVIEW"


def test_lookalike_vendor_is_never_approved(procurement):
    invoice_id = process("S13")
    assert status(invoice_id) == "NEEDS_REVIEW"
    assert invoice_of(invoice_id).vendor_id is None


def test_implied_po_is_suggested_not_assumed(procurement):
    invoice_id = process("S14")
    assert status(invoice_id) == "NEEDS_REVIEW"
    assert rules_of(invoice_id)["PO-001"] == "review"
    assert po("PO-2026-0110").consumed_amount == 0


def test_currency_mismatch_goes_to_review(procurement):
    invoice_id = process("S15")
    assert status(invoice_id) == "NEEDS_REVIEW"
    assert rules_of(invoice_id)["PO-005"] == "review"


def test_lapsed_po_goes_to_review(procurement):
    invoice_id = process("S16")
    assert status(invoice_id) == "NEEDS_REVIEW"
    assert rules_of(invoice_id)["PO-004"] == "review"


def test_tax_inclusive_invoice_is_approved(procurement):
    assert status(process("S08")) == "APPROVED"


def test_bundled_line_tying_to_the_full_balance_is_approved(procurement):
    process("S05")
    invoice_id = process("S06")
    assert status(invoice_id) == "APPROVED"
    assert rules_of(invoice_id)["PO-006"] == "info"
    order = po("PO-2026-0105")
    assert order.consumed_amount == order.approved_amount
    assert all(line.consumed_quantity == line.quantity for line in order.line_items)


def test_near_identical_invoice_is_a_possible_duplicate(procurement):
    process("S10")
    invoice_id = process("S11")
    assert status(invoice_id) == "NEEDS_REVIEW"
    assert rules_of(invoice_id)["DUP-004"] == "review"


def test_failed_stage_events_are_recorded_for_a_corrupt_pdf(procurement):
    invoice_id = process("D01", data=b"%PDF-1.7 this is not really a pdf")
    assert status(invoice_id) == "FAILED"
    s = db.get_session_factory()()
    run = s.scalar(select(ProcessingRun).where(ProcessingRun.invoice_id == invoice_id))
    events = list(s.scalars(select(ProcessingEvent).where(ProcessingEvent.run_id == run.id).order_by(ProcessingEvent.seq)))
    s.close()
    assert run.status == "failed"
    assert events[-1].stage == "file_validation" and events[-1].status == "failed"
    assert "damaged" in events[-1].message


def test_every_stage_runs_in_order_and_ocr_is_skipped_for_text_pdfs(procurement):
    invoice_id = process("D01")
    s = db.get_session_factory()()
    run = s.scalar(select(ProcessingRun).where(ProcessingRun.invoice_id == invoice_id))
    events = list(s.scalars(select(ProcessingEvent).where(ProcessingEvent.run_id == run.id).order_by(ProcessingEvent.seq)))
    s.close()
    finished = [(e.stage, e.status) for e in events if e.status not in ("running", "progress")]
    assert [stage for stage, _ in finished] == [
        "file_validation", "pdf_extraction", "ocr", "field_extraction", "vendor_verification",
        "po_matching", "duplicate_detection", "financial_validation", "decision",
    ]
    assert dict(finished)["ocr"] == "skipped"
    assert all(e.duration_ms is not None for e in events if e.status not in ("running", "progress"))
    # Steps inside a stage are recorded too: here, why the local parser read the fields.
    steps = [e for e in events if e.status == "progress"]
    assert [e.stage for e in steps] == ["field_extraction"]
    assert steps[0].data == {"kind": "local", "reason": "missing_key"}
    assert "local parser" in steps[0].message


def test_second_page_of_small_print_is_not_mistaken_for_totals(procurement):
    invoice = invoice_of(process("S04"))
    assert invoice.page_count == 2
    assert invoice.status == "APPROVED"
    assert str(invoice.total_amount) == "20700.0000"


def test_a_rejected_duplicate_raises_one_work_item_not_three(procurement):
    """It also "exceeds the PO", but only because the original consumed it."""
    process("D01")
    copy = process("D02")
    assert rules_of(copy)["FIN-006"] == "review", "the rule result itself stays visible"
    s = db.get_session_factory()()
    items = list(s.scalars(select(InvoiceException).where(InvoiceException.invoice_id == copy)))
    s.close()
    assert [item.exception_type for item in items] == ["confirmed_duplicate"]


def test_single_line_match_reads_naturally(procurement):
    from app.models import ValidationResult

    process("D08")
    process("D09")
    invoice_id = process("D10")
    s = db.get_session_factory()()
    rule = s.scalar(select(ValidationResult).where(
        ValidationResult.invoice_id == invoice_id, ValidationResult.rule_code == "PO-006"))
    s.close()
    assert rule.message == "The invoice line matched PO-2026-0207."
