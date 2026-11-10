"""Rules about the extraction itself: is enough known, and is it trustworthy?"""
from __future__ import annotations

from ..extraction.grounding import reconciles
from ..extraction.schema import ExtractedInvoice, FieldEvidence
from .types import INFO, PASS, REVIEW, RuleResult

STAGE = "field_extraction"
REQUIRED = {
    "vendor_name": "vendor name",
    "invoice_number": "invoice number",
    "invoice_date": "invoice date",
    "total": "total amount",
    "currency": "currency",
}
MATERIAL_UNCERTAINTY_LABELS = {
    "vendor_name": "vendor name",
    "vendor_tax_id": "vendor tax ID",
    "invoice_number": "invoice number",
    "po_reference": "PO reference",
    "currency": "currency",
    "subtotal": "subtotal",
    "tax_total": "tax",
    "total": "total amount",
}
MATERIAL_UNCERTAINTY = set(MATERIAL_UNCERTAINTY_LABELS)
LABELS = {
    "vendor_name": "vendor name",
    "vendor_tax_id": "vendor tax ID",
    "invoice_number": "invoice number",
    "invoice_date": "invoice date",
    "po_reference": "PO reference",
    "total": "total amount",
    "subtotal": "subtotal",
}


def check_completeness(data: ExtractedInvoice) -> RuleResult:
    missing = [label for name, label in REQUIRED.items() if getattr(data, name) in (None, "")]
    if missing:
        return RuleResult(
            "EXT-001", "Required fields present", STAGE, REVIEW,
            f"Could not read the {_join(missing)}. A person needs to confirm "
            f"{'this' if len(missing) == 1 else 'these'} from the document.",
            evidence={"missing_fields": missing},
        )
    return RuleResult(
        "EXT-001", "Required fields present", STAGE, PASS,
        "Vendor, invoice number, date, currency and total were all read.",
    )


def check_line_items(data: ExtractedInvoice) -> RuleResult:
    if not data.line_items:
        return RuleResult(
            "EXT-003", "Line items read", STAGE, REVIEW,
            "No line items could be read, so nothing can be matched to a purchase order.",
        )
    return RuleResult(
        "EXT-003", "Line items read", STAGE, PASS,
        f"{len(data.line_items)} line item{'s' if len(data.line_items) != 1 else ''} read.",
    )


def check_evidence(
    data: ExtractedInvoice,
    evidence: dict[str, FieldEvidence],
    *,
    vendor_tax_id_confirmed: bool,
    po_reference_confirmed: bool,
) -> RuleResult:
    """Every important value must be traceable to the page.

    OCR scores long codes poorly whether or not they were read correctly, so a low
    score alone proves little. A low-confidence value is accepted only if something
    independent confirms it: an exact match to master data, or the invoice's own
    arithmetic. An invoice number has no such check, so it goes to a person.
    """
    arithmetic = reconciles(data)
    arithmetic_ok = arithmetic["subtotal_tax_to_total"] is True and arithmetic["lines_to_subtotal"] is not False
    confirmed = {
        "vendor_tax_id": vendor_tax_id_confirmed,
        "po_reference": po_reference_confirmed,
        "total": arithmetic_ok,
        "subtotal": arithmetic_ok,
    }
    unsupported, weak, corroborated = [], [], []
    for name, label in LABELS.items():
        status = evidence.get(name, FieldEvidence(status="missing")).status
        if status == "not_found":
            unsupported.append(label)
        elif status == "weak":
            (corroborated if confirmed.get(name) else weak).append(label)

    if unsupported:
        return RuleResult(
            "EXT-002", "Values traceable to the page", STAGE, REVIEW,
            f"The extracted {_join(unsupported)} could not be found anywhere on the page, so "
            f"{'it' if len(unsupported) == 1 else 'they'} cannot be trusted without a check.",
            evidence={"not_found_on_page": unsupported},
        )
    if weak:
        return RuleResult(
            "EXT-002", "Values traceable to the page", STAGE, REVIEW,
            f"The {_join(weak)} {'was' if len(weak) == 1 else 'were'} read with low OCR confidence "
            "and nothing else confirms the reading. Please check it against the scan.",
            evidence={"low_confidence": weak},
        )
    if corroborated:
        return RuleResult(
            "EXT-002", "Values traceable to the page", STAGE, INFO,
            f"The {_join(corroborated)} had low OCR confidence but "
            f"{'was' if len(corroborated) == 1 else 'were'} independently confirmed by master "
            "data or the invoice's arithmetic.",
            evidence={"corroborated": corroborated},
        )
    return RuleResult(
        "EXT-002", "Values traceable to the page", STAGE, PASS,
        "Every key value was located on the page.",
    )


def check_uncertainty(data: ExtractedInvoice) -> RuleResult:
    """Honours what the extractor itself was unsure about.

    A value that drives money or matching must be confirmed. A date whose day and month
    could be swapped is only noted: it was resolved from the invoice's locale, and it
    changes no amount. PO validity is still checked against the date as read.
    """
    code, name = "EXT-004", "Readings marked uncertain"
    fields = set(data.uncertain_fields)
    material = sorted(fields & MATERIAL_UNCERTAINTY)
    lines = sorted(field for field in fields if field.startswith("line_items."))
    if material or lines:
        labels = [MATERIAL_UNCERTAINTY_LABELS.get(field, field.replace("_", " ")) for field in material]
        if lines:
            labels.append("line item values")
        return RuleResult(code, name, STAGE, REVIEW,
                          f"The extractor could not read the {_join(labels)} with confidence.",
                          evidence={"uncertain_fields": sorted(fields)})
    if fields:
        labels = [field.replace("_", " ") for field in sorted(fields)]
        return RuleResult(code, name, STAGE, INFO,
                          f"The {_join(labels)} could be read two ways. The invoice's locale was used.",
                          evidence={"uncertain_fields": sorted(fields)})
    return RuleResult(code, name, STAGE, PASS, "Nothing was marked as uncertain.")


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]
