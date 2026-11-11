"""Duplicate detection.

Several independent signals are combined into one of three classes:
  confirmed            conclusive evidence: rejected.
  possible             suspicious but not conclusive: sent to a person.
  similar_legitimate   related but not a duplicate, such as a second invoice on a PO.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..extraction.normalize import normalize_identifier, normalize_vendor_name
from ..extraction.schema import ExtractedInvoice, FieldEvidence
from ..models import Invoice
from .types import INFO, PASS, REJECT, REVIEW, RuleResult, fmt

STAGE = "duplicate_detection"
DATE_WINDOW = timedelta(days=3)
CONTENT_DATE_WINDOW = timedelta(days=14)
NUMBER_SIMILARITY = 80
CONTENT_SIMILARITY = 97
COMPARABLE = ("APPROVED", "NEEDS_REVIEW", "REJECTED")


@dataclass
class DuplicateFinding:
    classification: str = "none"
    matches: list[dict] = field(default_factory=list)


def _reference(invoice: Invoice, signal: str) -> dict:
    return {
        "invoice_id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "file_name": invoice.file_name,
        "status": invoice.status,
        "submitted_at": invoice.submitted_at.isoformat(),
        "signal": signal,
    }


def _label(invoice: Invoice) -> str:
    return invoice.invoice_number or invoice.file_name


def _same_vendor(invoice: Invoice, vendor_id: str | None, vendor_name: str) -> bool:
    if vendor_id and invoice.vendor_id:
        return invoice.vendor_id == vendor_id
    return bool(vendor_name) and normalize_vendor_name(invoice.vendor_name_raw) == vendor_name


def check_duplicates(
    session: Session,
    invoice: Invoice,
    data: ExtractedInvoice,
    vendor_id: str | None,
    evidence: dict[str, FieldEvidence],
    po_id: int | None,
) -> tuple[DuplicateFinding, list[RuleResult]]:
    # A dataset is one company's books, so only that company's earlier invoices count.
    earlier = list(session.scalars(
        select(Invoice).where(
            Invoice.id != invoice.id,
            Invoice.dataset_id == invoice.dataset_id,
            Invoice.status.in_(COMPARABLE),
            Invoice.submitted_at <= invoice.submitted_at,
        ).order_by(Invoice.submitted_at)
    ))
    vendor_name = normalize_vendor_name(data.vendor_name)
    number = normalize_identifier(data.invoice_number)
    rules: list[RuleResult] = []
    confirmed: list[dict] = []
    possible: list[dict] = []

    # 1. Identical file: conclusive whatever it is called.
    same_file = [other for other in earlier if other.file_sha256 == invoice.file_sha256]
    if same_file:
        first = same_file[0]
        confirmed.append(_reference(first, "file_hash"))
        rules.append(RuleResult(
            "DUP-001", "Identical file", STAGE, REJECT,
            f"This file is byte-for-byte identical to \"{first.file_name}\" "
            f"({_label(first)}), submitted {first.submitted_at:%d %b %Y}.",
            {"sha256": invoice.file_sha256, "matches": [_reference(o, "file_hash") for o in same_file]},
        ))
    else:
        rules.append(RuleResult("DUP-001", "Identical file", STAGE, PASS,
                                "No earlier submission has this file hash.",
                                {"sha256": invoice.file_sha256}))

    # 2. Same content in a different file, such as a re-saved or re-exported PDF.
    same_content = [
        other for other in earlier
        if invoice.content_fingerprint and other.content_fingerprint == invoice.content_fingerprint
        and other.file_sha256 != invoice.file_sha256
    ]
    if same_content and not same_file:
        first = same_content[0]
        confirmed.append(_reference(first, "content"))
        rules.append(RuleResult(
            "DUP-002", "Identical content", STAGE, REJECT,
            f"This is a different file, but its text is identical to {_label(first)}.",
            {"matches": [_reference(o, "content") for o in same_content]},
        ))

    # 3. Same vendor and invoice number.
    candidates = [o for o in earlier if _same_vendor(o, vendor_id, vendor_name)]
    numbered = [o for o in candidates if number and o.invoice_number_normalized == number]
    values_reliable = all(
        evidence.get(name, FieldEvidence(status="missing")).status in ("verified", "corrected")
        for name in ("invoice_number", "total")
    )
    conclusive = [
        o for o in numbered
        if o.total_amount == data.total and o.invoice_date == data.invoice_date and values_reliable
    ]
    if conclusive and not same_file and not same_content:
        first = conclusive[0]
        confirmed.append(_reference(first, "vendor_number_date_amount"))
        rules.append(RuleResult(
            "DUP-003", "Same invoice number", STAGE, REJECT,
            f"Vendor, invoice number {data.invoice_number}, date and amount all match an invoice "
            f"submitted {first.submitted_at:%d %b %Y} as \"{first.file_name}\". The file differs but "
            "the invoice is the same.",
            {"matches": [_reference(o, "vendor_number_date_amount") for o in conclusive]},
        ))
    elif numbered and not same_file and not same_content:
        first = numbered[0]
        possible.append(_reference(first, "vendor_number"))
        differences = []
        if first.total_amount != data.total:
            differences.append(f"amount {fmt(first.total_amount)} then, {fmt(data.total)} now")
        if first.invoice_date != data.invoice_date:
            differences.append("a different date")
        detail = f" with {' and '.join(differences)}" if differences else ""
        rules.append(RuleResult(
            "DUP-003", "Same invoice number", STAGE, REVIEW,
            f"Invoice number {data.invoice_number} was already used by this vendor{detail}. This may be "
            "a revision or a mistake.",
            {"matches": [_reference(o, "vendor_number") for o in numbered]},
        ))
    elif not same_file and not same_content:
        rules.append(RuleResult("DUP-003", "Same invoice number", STAGE, PASS,
                                "This vendor has not used this invoice number before."))

    # 4. Same amount at almost the same time under another number.
    if data.total is not None and data.invoice_date is not None:
        near = [
            o for o in candidates
            if o not in numbered and o not in same_file and o not in same_content
            and o.total_amount == data.total and o.invoice_date is not None
            and abs(o.invoice_date - data.invoice_date) <= DATE_WINDOW
        ]
        if near:
            first = near[0]
            similarity = round(fuzz.ratio(number, first.invoice_number_normalized or ""))
            possible.append(_reference(first, "amount_and_date"))
            closeness = (f"a very similar number ({first.invoice_number}, {similarity}% alike)"
                         if similarity >= NUMBER_SIMILARITY else f"number {first.invoice_number}")
            rules.append(RuleResult(
                "DUP-004", "Same amount and date", STAGE, REVIEW,
                f"Same vendor and same amount, {fmt(data.total, data.currency)}, within 3 days of an invoice "
                f"with {closeness}.",
                {"matches": [_reference(o, "amount_and_date") for o in near], "number_similarity": similarity},
            ))

    # 5. Near-identical text under a different number and a nearby date, which is what
    # re-keying an invoice looks like. Similar text means little alone: one vendor's
    # invoices share a template, so split and recurring invoices are always alike. The
    # amount must match too, and the date must be close, to rule those out.
    if invoice.normalized_text and not confirmed and data.total is not None and data.invoice_date is not None:
        for other in candidates:
            if other in numbered or not other.normalized_text:
                continue
            if any(match["invoice_id"] == other.id for match in possible):
                continue
            if other.total_amount != data.total or other.invoice_date is None:
                continue
            if abs(other.invoice_date - data.invoice_date) > CONTENT_DATE_WINDOW:
                continue
            score = fuzz.ratio(invoice.normalized_text, other.normalized_text)
            if score >= CONTENT_SIMILARITY:
                possible.append(_reference(other, "content_similarity"))
                rules.append(RuleResult(
                    "DUP-005", "Near-identical content", STAGE, REVIEW,
                    f"Same amount within two weeks, and the document text is {round(score)}% identical "
                    f"to {_label(other)}.",
                    {"matches": [_reference(other, "content_similarity")], "similarity": round(score)},
                ))
                break

    if confirmed:
        return DuplicateFinding("confirmed", confirmed), rules
    if possible:
        return DuplicateFinding("possible", possible), rules

    # 6. Other invoices on the same PO are normal, and worth saying so.
    siblings = [o for o in candidates if po_id is not None and o.po_id == po_id]
    if siblings:
        rules.append(RuleResult(
            "DUP-006", "Related invoices", STAGE, INFO,
            f"{len(siblings)} other invoice{'s' if len(siblings) != 1 else ''} from this vendor "
            f"reference{'s' if len(siblings) == 1 else ''} the same PO, with different numbers and amounts. "
            "Treated as split billing, not as duplicates.",
            {"matches": [_reference(o, "same_po") for o in siblings]},
        ))
        return DuplicateFinding("similar_legitimate", [_reference(o, "same_po") for o in siblings]), rules
    return DuplicateFinding("none"), rules
