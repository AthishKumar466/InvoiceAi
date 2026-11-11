"""The processing pipeline.

Every stage is written to the database as it starts and as it finishes, and the live
view is simply a reader of those rows. Nothing is simulated: if a stage is shown as
complete, it ran, and the times shown are the times it took.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import audit
from ..config import get_settings
from ..db import get_session_factory, utcnow
from ..extraction.document import (
    DocumentContent,
    PdfValidationError,
    has_usable_text,
    open_pdf,
    read_text_layer,
)
from ..extraction.grounding import band, build_evidence, evidence_score
from ..extraction.normalize import content_fingerprint, normalize_content, normalize_identifier
from ..extraction.ocr import OcrUnavailable, ocr_document
from ..extraction.schema import ExtractedInvoice, FieldEvidence
from ..extraction.service import FixtureExtractor, extract_fields
from ..models import (
    Decision,
    Invoice,
    InvoiceException,
    InvoiceLineItem,
    ProcessingEvent,
    ProcessingRun,
    ValidationResult,
)
from ..rules.allocation import AllocationConflict, commit_allocation, release_allocations
from ..rules.decision import APPROVED, NEEDS_REVIEW, REJECTED, outcome_of, reasons_of, summarize
from ..rules.duplicates import DuplicateFinding, check_duplicates
from ..rules.extraction_checks import (
    check_completeness,
    check_evidence,
    check_line_items,
    check_uncertainty,
)
from ..rules.financial import FinancialResult, validate_financials
from ..rules.po_match import PoMatch, match_purchase_order
from ..rules.types import REJECT, REVIEW, RuleResult
from ..rules.vendor import VendorMatch, verify_vendor
from ..storage import load_document

logger = logging.getLogger("invoiceai.pipeline")

MIN_FINGERPRINT_TEXT = 100
MAX_STORED_TEXT = 20_000

SOURCE_LABELS = {
    "gemini": "Gemini",
    "cache": "cached Gemini result",
    "local": "local parser",
    "fixture": "test fixture",
}

EXCEPTION_TYPES = {
    "DUP-001": ("confirmed_duplicate", "critical", "Confirmed duplicate"),
    "DUP-002": ("confirmed_duplicate", "critical", "Confirmed duplicate"),
    "DUP-004": ("possible_duplicate", "warning", "Possible duplicate"),
    "DUP-005": ("possible_duplicate", "warning", "Possible duplicate"),
    "EXT-002": ("extraction_uncertainty", "warning", "Extraction uncertainty"),
    "EXT-003": ("missing_field", "warning", "Line items missing"),
    "EXT-004": ("extraction_uncertainty", "warning", "Extraction uncertainty"),
    "VEN-001": ("vendor_mismatch", "warning", "Vendor mismatch"),
    "VEN-002": ("vendor_mismatch", "warning", "Vendor not approved"),
    "PO-001": ("po_mismatch", "warning", "PO reference problem"),
    "PO-002": ("po_mismatch", "warning", "PO belongs to another vendor"),
    "PO-003": ("po_mismatch", "warning", "PO not billable"),
    "PO-004": ("po_mismatch", "warning", "PO validity problem"),
    "PO-005": ("po_mismatch", "warning", "Currency mismatch"),
    "PO-006": ("partial_match", "warning", "Partial PO match"),
    "FIN-001": ("amount_discrepancy", "warning", "Line arithmetic discrepancy"),
    "FIN-002": ("amount_discrepancy", "warning", "Lines do not add up"),
    "FIN-003": ("amount_discrepancy", "warning", "Tax discrepancy"),
    "FIN-004": ("amount_discrepancy", "warning", "Total discrepancy"),
    "FIN-005": ("amount_discrepancy", "warning", "Price outside tolerance"),
    "FIN-006": ("amount_discrepancy", "warning", "Quantity exceeds PO"),
    "FIN-007": ("amount_discrepancy", "warning", "Exceeds PO balance"),
    "FIN-008": ("amount_discrepancy", "warning", "Variance outside tolerance"),
    "FIN-009": ("amount_discrepancy", "warning", "PO balance taken by another invoice"),
}


class StageRecorder:
    """Writes stage events. Each is committed at once so the live view sees it."""

    def __init__(self, session: Session, run: ProcessingRun):
        self.session = session
        self.run = run
        self.seq = session.scalar(
            select(func.coalesce(func.max(ProcessingEvent.seq), 0)).where(ProcessingEvent.run_id == run.id)
        )
        self.started: dict[str, float] = {}
        self.total_ms = 0

    def _write(self, stage: str, status: str, message: str, data: dict | None, duration_ms: int | None):
        self.seq += 1
        self.session.add(ProcessingEvent(
            run_id=self.run.id, seq=self.seq, stage=stage, status=status,
            message=message[:500], data=data, duration_ms=duration_ms,
        ))
        self.run.current_stage = stage
        self.session.commit()

    def begin(self, stage: str, message: str) -> None:
        self.started[stage] = time.perf_counter()
        self._write(stage, "running", message, None, None)

    def _elapsed(self, stage: str) -> int:
        started = self.started.pop(stage, None)
        elapsed = 0 if started is None else round((time.perf_counter() - started) * 1000)
        self.total_ms += elapsed
        return elapsed

    def complete(self, stage: str, message: str, data: dict | None = None) -> None:
        self._write(stage, "completed", message, data, self._elapsed(stage))

    def skip(self, stage: str, message: str, data: dict | None = None) -> None:
        self._write(stage, "skipped", message, data, self._elapsed(stage))

    def fail(self, stage: str, message: str, data: dict | None = None) -> None:
        self._write(stage, "failed", message, data, self._elapsed(stage))

    def progress(self, stage: str, message: str, data: dict | None = None) -> None:
        """A step inside a running stage, such as which model is being asked. It does
        not change the stage's status or its timing."""
        self._write(stage, "progress", message, data, None)


def _rule_view(rules: list[RuleResult]) -> dict:
    """The stage's checks as the live view shows them, with its worst outcome."""
    ranking = {"reject": 3, "review": 2, "info": 1, "pass": 0, "skipped": -1}
    worst = max((rule.outcome for rule in rules), key=lambda o: ranking[o], default="pass")
    return {
        "result": worst,
        "rules": [{"code": r.code, "name": r.name, "outcome": r.outcome, "message": r.message} for r in rules],
    }


def _headline(rules: list[RuleResult], fallback: str) -> str:
    for outcome in (REJECT, REVIEW):
        for rule in rules:
            if rule.outcome == outcome:
                return rule.message
    return fallback


def _store_extraction(
    session: Session, invoice: Invoice, data: ExtractedInvoice, evidence: dict[str, FieldEvidence],
    score: int, deductions: list[dict], content: DocumentContent, outcome,
) -> None:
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
    invoice.extraction_method = content.method
    invoice.extraction_source = outcome.source
    invoice.extraction_model = outcome.model
    invoice.evidence_score = score
    invoice.extraction = data.model_dump(mode="json")
    invoice.evidence = {
        "fields": {name: item.model_dump() for name, item in evidence.items()},
        "score": score, "band": band(score), "deductions": deductions,
        "ocr_confidence": content.ocr_confidence,
        "fallback_reason": outcome.fallback_reason,
        "fallback_kind": outcome.fallback_kind,
        "mode": outcome.mode,
        "ai_attempts": outcome.attempts,
    }
    text = normalize_content(content.text)
    invoice.normalized_text = text[:MAX_STORED_TEXT]
    invoice.content_fingerprint = content_fingerprint(content.text) if len(text) >= MIN_FINGERPRINT_TEXT else None
    invoice.line_items.clear()
    session.flush()
    for line in data.line_items:
        invoice.line_items.append(InvoiceLineItem(
            line_no=line.line_no, sku=line.sku, description=line.description,
            quantity=line.quantity, unit_price=line.unit_price, line_total=line.line_total,
        ))
    session.flush()


@dataclass
class Evaluation:
    vendor: VendorMatch
    po: PoMatch
    duplicates: DuplicateFinding
    financial: FinancialResult
    rules: list[RuleResult]


def evaluate(
    session: Session, recorder: StageRecorder, invoice: Invoice, data: ExtractedInvoice,
    evidence: dict[str, FieldEvidence],
) -> Evaluation:
    """Stages 5 to 8. Pure business rules, also re-run after a human correction."""
    dataset_name = invoice.dataset.name if invoice.dataset else "the vendor master"
    recorder.begin("vendor_verification", f"Checking the vendor master of {dataset_name}")
    vendor_match, vendor_rules = verify_vendor(session, data, evidence, invoice.dataset_id)
    invoice.vendor_id = vendor_match.vendor.id if vendor_match.vendor else None
    recorder.complete(
        "vendor_verification", _headline(vendor_rules, vendor_rules[0].message),
        {**_rule_view(vendor_rules), "vendor_id": invoice.vendor_id,
         "vendor_code": vendor_match.vendor.code if vendor_match.vendor else None,
         "vendor_name": vendor_match.vendor.name if vendor_match.vendor else None, "method": vendor_match.method},
    )

    recorder.begin("po_matching", f"Looking up the purchase order in {dataset_name} and comparing lines")
    po_match, po_rules = match_purchase_order(session, data, vendor_match.vendor, evidence, invoice.dataset_id)
    invoice.po_id = po_match.po.id if po_match.po else None
    by_number = {line.line_no: line for line in invoice.line_items}
    for line in invoice.line_items:
        line.po_line_id, line.match_status, line.match_score = None, None, None
    for match in po_match.line_matches:
        row = by_number.get(match.line.line_no)
        if row is not None:
            row.po_line_id = match.po_line.id if match.po_line else None
            row.match_status = match.status
            row.match_score = match.score
    recorder.complete(
        "po_matching", _headline(po_rules, po_rules[-1].message),
        {**_rule_view(po_rules), "po_number": po_match.po.po_number if po_match.po else None,
         "method": po_match.method, "coverage": po_match.coverage},
    )

    recorder.begin("duplicate_detection", f"Comparing against earlier invoices checked against {dataset_name}")
    finding, duplicate_rules = check_duplicates(session, invoice, data, invoice.vendor_id, evidence, invoice.po_id)
    recorder.complete(
        "duplicate_detection",
        _headline(duplicate_rules, duplicate_rules[-1].message if finding.classification == "similar_legitimate"
                  else "No duplicate found."),
        {**_rule_view(duplicate_rules), "classification": finding.classification, "matches": finding.matches},
    )

    recorder.begin("financial_validation", "Recalculating totals and comparing with the PO")
    financial = validate_financials(data, po_match)
    recorder.complete(
        "financial_validation", _headline(financial.rules, "All financial checks passed."),
        {**_rule_view(financial.rules), **financial.calculations},
    )

    extraction_rules = [
        check_completeness(data),
        check_line_items(data),
        check_evidence(
            data, evidence,
            vendor_tax_id_confirmed=vendor_match.tax_id_confirmed,
            po_reference_confirmed=po_match.confirmed_reference,
        ),
        check_uncertainty(data),
    ]
    rules = extraction_rules + vendor_rules + po_rules + duplicate_rules + financial.rules
    return Evaluation(vendor_match, po_match, finding, financial, rules)


def sync_exceptions(session: Session, invoice: Invoice, rules: list[RuleResult]) -> None:
    """Keeps open work items in step with the latest rule results."""
    blocking = {rule.code: rule for rule in rules if rule.blocking}
    # A confirmed violation settles the invoice, so what follows from it is not extra work.
    # A rejected duplicate "exceeds the PO" only because its original already used the PO.
    # Those rule results stay on the invoice; they just do not become separate work items.
    if any(rule.outcome == REJECT for rule in rules):
        blocking = {code: rule for code, rule in blocking.items() if rule.outcome == REJECT}
    open_rows = list(session.scalars(
        select(InvoiceException).where(InvoiceException.invoice_id == invoice.id, InvoiceException.status == "open")
    ))
    existing = {row.rule_code: row for row in open_rows}
    for code, row in existing.items():
        if code in blocking:
            row.detail = blocking[code].message
        else:
            row.status = "resolved"
            row.resolved_by = "system"
            row.resolved_at = utcnow()
            row.resolution = "Cleared by the latest validation."
    for code, rule in blocking.items():
        if code in existing:
            continue
        exception_type, severity, title = EXCEPTION_TYPES.get(code, ("po_mismatch", "warning", rule.name))
        if code == "DUP-003":
            exception_type, title = (
                ("confirmed_duplicate", "Confirmed duplicate") if rule.outcome == REJECT
                else ("possible_duplicate", "Possible duplicate")
            )
        if code == "EXT-001":
            unreadable = invoice.extraction_method == "ocr"
            exception_type = "unreadable_field" if unreadable else "missing_field"
            title = "Unreadable field" if unreadable else "Missing field"
        if code == "EXT-002" and rule.evidence and "low_confidence" in rule.evidence:
            exception_type, title = "unreadable_field", "Low confidence reading"
        if rule.outcome == REJECT:
            severity = "critical"
        session.add(InvoiceException(
            invoice_id=invoice.id, exception_type=exception_type, severity=severity,
            rule_code=code, title=title, detail=rule.message,
        ))


def _context(invoice: Invoice, evaluation: Evaluation) -> dict:
    return {
        "invoice_label": f"Invoice {invoice.invoice_number}" if invoice.invoice_number else "This invoice",
        "vendor_name": evaluation.vendor.vendor.name if evaluation.vendor.vendor else invoice.vendor_name_raw,
        "po_number": evaluation.po.po.po_number if evaluation.po.po else None,
    }


def _persist_decision(
    session: Session, invoice: Invoice, run: ProcessingRun, evaluation: Evaluation,
    rules: list[RuleResult], kind: str,
) -> str:
    recommended = outcome_of(rules)
    outcome = NEEDS_REVIEW if kind == "revalidation" else recommended
    context = _context(invoice, evaluation)
    if kind == "revalidation" and recommended == APPROVED:
        summary = (f"All checks pass after the correction. {context['invoice_label']} still needs a "
                   "reviewer to confirm it before it can be approved.")
    elif kind == "revalidation" and recommended == REJECTED:
        summary = "After the correction the rules recommend rejection. " + summarize(recommended, rules, context)
    else:
        summary = summarize(outcome, rules, context)

    for rule in rules:
        session.add(ValidationResult(
            run_id=run.id, invoice_id=invoice.id, rule_code=rule.code, rule_name=rule.name, stage=rule.stage,
            outcome=rule.outcome, message=rule.message, evidence=rule.evidence, calculation=rule.calculation,
        ))
    session.execute(
        update(Decision).where(Decision.invoice_id == invoice.id, Decision.is_current.is_(True))
        .values(is_current=False)
    )
    session.add(Decision(
        invoice_id=invoice.id, run_id=run.id, outcome=outcome, recommended_outcome=recommended,
        summary=summary, reasons=reasons_of(rules),
        rules_executed=sum(1 for rule in rules if rule.outcome != "skipped"),
        calculations=evaluation.financial.calculations, decided_by="system",
    ))
    invoice.status = outcome
    invoice.review_state = None
    if kind == "revalidation":
        invoice.review_state = {
            APPROVED: "ready_for_approval", REJECTED: "recommend_reject"
        }.get(recommended, "needs_attention")
    invoice.decided_at = None if outcome == NEEDS_REVIEW else utcnow()
    sync_exceptions(session, invoice, rules)
    return outcome


def decide_and_store(
    session: Session, recorder: StageRecorder, invoice: Invoice, run: ProcessingRun,
    evaluation: Evaluation, kind: str,
) -> str:
    """Stage 9. The decision and any PO consumption commit together or not at all."""
    recorder.begin("decision", "Applying the decision rules")
    rules = evaluation.rules
    outcome = _persist_decision(session, invoice, run, evaluation, rules, kind)
    if outcome == APPROVED and evaluation.financial.allocation is not None:
        try:
            commit_allocation(session, invoice.id, evaluation.financial.allocation)
        except AllocationConflict as conflict:
            session.rollback()
            invoice = session.get(Invoice, invoice.id)
            rules = rules + [RuleResult(
                "FIN-009", "PO balance at approval", "financial_validation", REVIEW,
                f"{conflict} Another invoice used the balance while this one was being processed.",
            )]
            evaluation.rules = rules
            outcome = _persist_decision(session, invoice, run, evaluation, rules, kind)
    session.commit()

    decision = session.scalar(
        select(Decision).where(Decision.invoice_id == invoice.id, Decision.is_current.is_(True))
    )
    recorder.complete("decision", decision.summary, {
        "outcome": outcome, "recommended_outcome": decision.recommended_outcome,
        "result": {"APPROVED": "pass", "NEEDS_REVIEW": "review", "REJECTED": "reject"}[outcome],
        "rules_executed": decision.rules_executed,
    })
    return outcome


def _finish_run(session: Session, run: ProcessingRun, invoice: Invoice, recorder: StageRecorder) -> None:
    run.status = "completed"
    run.finished_at = utcnow()
    run.current_stage = None
    invoice.processing_ms = recorder.total_ms
    session.commit()


def _audit_evaluation(invoice: Invoice, evaluation: Evaluation) -> None:
    vendor_rule = next(r for r in evaluation.rules if r.code == "VEN-001")
    po_rule = next(r for r in evaluation.rules if r.code == "PO-001")
    audit.record("vendor.verified", vendor_rule.message, invoice_id=invoice.id,
                 detail={"method": evaluation.vendor.method, "vendor_id": invoice.vendor_id})
    audit.record("po.matched", po_rule.message, invoice_id=invoice.id,
                 detail={"method": evaluation.po.method, "coverage": evaluation.po.coverage})
    audit.record("duplicate.checked", f"Duplicate check: {evaluation.duplicates.classification.replace('_', ' ')}.",
                 invoice_id=invoice.id, detail={"classification": evaluation.duplicates.classification})
    failed = [r.code for r in evaluation.rules if r.blocking and r.stage == "financial_validation"]
    audit.record("validation.completed",
                 "Financial validation passed." if not failed else f"Financial validation flagged {', '.join(failed)}.",
                 invoice_id=invoice.id, detail={"flagged": failed})


def _execute(
    session: Session, recorder: StageRecorder, invoice: Invoice, run: ProcessingRun, *,
    allow_ai: bool, force_refresh: bool, fixture: FixtureExtractor | None,
) -> None:
    settings = get_settings()

    recorder.begin("file_validation", "Validating the file")
    pdf_bytes = load_document(invoice.storage_key)
    try:
        document = open_pdf(pdf_bytes, settings.max_pdf_pages)
    except PdfValidationError as error:
        recorder.fail("file_validation", str(error))
        run.status, run.error, run.finished_at = "failed", str(error), utcnow()
        invoice.status = "FAILED"
        session.commit()
        audit.record("processing.failed", f"Could not process the file: {error}", invoice_id=invoice.id)
        return
    invoice.page_count = document.page_count
    recorder.complete("file_validation", f"Valid PDF, {document.page_count} page{'s' if document.page_count != 1 else ''}.", {
        "pages": document.page_count, "size_bytes": invoice.file_size, "sha256": invoice.file_sha256,
    })

    try:
        recorder.begin("pdf_extraction", "Reading the PDF text layer")
        content = read_text_layer(document)
        usable = has_usable_text(content)
        recorder.complete(
            "pdf_extraction",
            f"Found {len(content.words)} words in the text layer." if usable
            else "No usable text layer: this looks like a scanned image.",
            {"words": len(content.words), "has_text_layer": usable},
        )

        recorder.begin("ocr", "Checking whether OCR is needed")
        if usable:
            recorder.skip("ocr", "Not needed, because the PDF has a text layer.")
        else:
            try:
                content = ocr_document(document)
                recorder.complete(
                    "ocr", f"Read {len(content.words)} words by OCR at {content.ocr_confidence}% mean confidence.",
                    {"words": len(content.words), "mean_confidence": content.ocr_confidence},
                )
            except OcrUnavailable as error:
                recorder.fail("ocr", str(error))
    finally:
        document.close()

    recorder.begin("field_extraction", "Extracting invoice fields")
    session.commit()
    outcome = extract_fields(
        session, sha256=invoice.file_sha256, content=content, pdf_bytes=pdf_bytes,
        allow_ai=allow_ai, force_refresh=force_refresh, fixture=fixture,
        on_progress=lambda text, facts: recorder.progress("field_extraction", text, facts),
    )
    data = outcome.data
    evidence = build_evidence(data, content)
    score, deductions = evidence_score(data, evidence, content)
    _store_extraction(session, invoice, data, evidence, score, deductions, content, outcome)
    label = SOURCE_LABELS[outcome.source]
    backup = outcome.source == "gemini" and any(item["role"] == "backup" for item in outcome.attempts)
    if outcome.model and outcome.source == "gemini":
        label = f"Gemini ({outcome.model})"
        if backup:
            failed = next(item for item in outcome.attempts if item["role"] == "main")
            label = f"Gemini ({outcome.model}, the backup model, after {failed['model']} was unavailable)"
    elif outcome.model and outcome.source == "cache":
        label = f"a saved Gemini result ({outcome.model})"
    message = f"Fields read by {label}. Evidence score {score}."
    if outcome.fallback_reason:
        message = f"{outcome.fallback_reason} Fields read by the local parser. Evidence score {score}."
    recorder.complete("field_extraction", message, {
        "source": outcome.source, "model": outcome.model, "mode": outcome.mode, "backup_used": backup,
        "attempts": outcome.attempts, "fallback_kind": outcome.fallback_kind,
        "fallback_reason": outcome.fallback_reason, "evidence_score": score, "band": band(score),
        "invoice_number": data.invoice_number, "vendor_name": data.vendor_name,
        "total": str(data.total) if data.total is not None else None, "currency": data.currency,
        "line_items": len(data.line_items),
    })
    audit.record(
        "extraction.completed", f"Fields extracted by {label} from {'OCR text' if content.method == 'ocr' else 'the PDF text layer'}.",
        invoice_id=invoice.id,
        detail={"source": outcome.source, "model": outcome.model, "method": content.method,
                "evidence_score": score, "fallback_reason": outcome.fallback_reason},
    )

    evaluation = evaluate(session, recorder, invoice, data, evidence)
    outcome_value = decide_and_store(session, recorder, invoice, run, evaluation, run.kind)
    _finish_run(session, run, invoice, recorder)
    _audit_evaluation(invoice, evaluation)
    decision = session.scalar(
        select(Decision).where(Decision.invoice_id == invoice.id, Decision.is_current.is_(True))
    )
    audit.record("decision.made", decision.summary, invoice_id=invoice.id,
                 detail={"outcome": outcome_value, "rules_executed": decision.rules_executed})


def _load_run(session: Session, invoice_id: str, run_id: str) -> tuple[Invoice, ProcessingRun]:
    invoice = session.get(Invoice, invoice_id)
    run = session.get(ProcessingRun, run_id)
    run.status = "running"
    invoice.status = "PROCESSING" if run.kind != "revalidation" else invoice.status
    session.commit()
    return invoice, run


def _mark_failed(invoice_id: str, run_id: str, stage: str | None, session: Session) -> None:
    session.rollback()
    run = session.get(ProcessingRun, run_id)
    invoice = session.get(Invoice, invoice_id)
    message = "An unexpected error stopped processing. The document was not decided."
    recorder = StageRecorder(session, run)
    recorder.fail(stage or "file_validation", message)
    run.status, run.error, run.finished_at, run.current_stage = "failed", message, utcnow(), None
    if run.kind != "revalidation":
        invoice.status = "FAILED"
    session.commit()
    audit.record("processing.failed", message, invoice_id=invoice_id)


def run_processing(
    invoice_id: str, run_id: str, *, allow_ai: bool = True, force_refresh: bool = False,
    fixture: FixtureExtractor | None = None,
) -> None:
    session = get_session_factory()()
    stage = None
    try:
        invoice, run = _load_run(session, invoice_id, run_id)
        recorder = StageRecorder(session, run)
        if run.kind == "reprocess":
            released = release_allocations(session, invoice.id)
            session.commit()
            if released:
                audit.record("po.released", f"Returned {released} to the PO before reprocessing.", invoice_id=invoice.id)
        _execute(session, recorder, invoice, run, allow_ai=allow_ai, force_refresh=force_refresh, fixture=fixture)
    except Exception:
        logger.exception("processing_failed invoice=%s run=%s", invoice_id, run_id)
        stage = session.scalar(select(ProcessingRun.current_stage).where(ProcessingRun.id == run_id))
        _mark_failed(invoice_id, run_id, stage, session)
    finally:
        session.close()


def run_revalidation(invoice_id: str, run_id: str) -> None:
    """Re-runs the business rules on corrected values. The document is not read again."""
    session = get_session_factory()()
    try:
        invoice, run = _load_run(session, invoice_id, run_id)
        recorder = StageRecorder(session, run)
        data = ExtractedInvoice.model_validate(invoice.extraction)
        evidence = {
            name: FieldEvidence.model_validate(item)
            for name, item in (invoice.evidence or {}).get("fields", {}).items()
        }
        evaluation = evaluate(session, recorder, invoice, data, evidence)
        decide_and_store(session, recorder, invoice, run, evaluation, "revalidation")
        _finish_run(session, run, invoice, recorder)
        decision = session.scalar(
            select(Decision).where(Decision.invoice_id == invoice.id, Decision.is_current.is_(True))
        )
        audit.record("validation.rerun", decision.summary, invoice_id=invoice.id,
                     detail={"recommended_outcome": decision.recommended_outcome})
    except Exception:
        logger.exception("revalidation_failed invoice=%s run=%s", invoice_id, run_id)
        stage = session.scalar(select(ProcessingRun.current_stage).where(ProcessingRun.id == run_id))
        _mark_failed(invoice_id, run_id, stage, session)
    finally:
        session.close()

