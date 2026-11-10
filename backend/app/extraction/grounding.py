"""Checks every extracted value against the page itself.

This is what lets InvoiceAI trust an extraction without trusting a model's opinion
of itself. Each value is searched for in the document's words. A value that cannot
be found did not come from the page, however it was produced. The positions also
drive the highlight in the PDF preview.

The evidence score is a rule-based summary for people. It is not a probability.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .document import DocumentContent, TextLine, Word
from .normalize import normalize_identifier, normalize_vendor_name, parse_amount, parse_date
from .schema import ExtractedInvoice, FieldEvidence

WEAK_OCR_CONFIDENCE = 70.0
ROUNDING_ALLOWANCE = Decimal("0.05")

CRITICAL_FIELDS = {
    "vendor_name": "Vendor name",
    "invoice_number": "Invoice number",
    "invoice_date": "Invoice date",
    "total": "Total amount",
}
IMPORTANT_FIELDS = {
    "po_reference": "PO reference",
    "currency": "Currency",
    "subtotal": "Subtotal",
    "vendor_tax_id": "Vendor tax ID",
}


@dataclass
class Located:
    words: list[Word]

    @property
    def page(self) -> int:
        return self.words[0].page

    @property
    def text(self) -> str:
        return " ".join(word.text for word in self.words)

    @property
    def confidence(self) -> float | None:
        values = [word.confidence for word in self.words if word.confidence is not None]
        return min(values) if values else None


def _evidence(found: Located | None, content: DocumentContent) -> FieldEvidence:
    if found is None:
        return FieldEvidence(status="not_found")
    width, height = content.page_sizes[found.page]
    confidence = found.confidence
    weak = confidence is not None and confidence < WEAK_OCR_CONFIDENCE
    return FieldEvidence(
        status="weak" if weak else "verified",
        page=found.page + 1,
        bbox=[
            round(min(word.x0 for word in found.words) / width, 4),
            round(min(word.y0 for word in found.words) / height, 4),
            round(max(word.x1 for word in found.words) / width, 4),
            round(max(word.y1 for word in found.words) / height, 4),
        ],
        matched_text=found.text,
        ocr_confidence=confidence,
    )


def _windows(content: DocumentContent, size: int):
    for line in content.lines:
        words = [word for cell in line.cells for word in cell.words]
        for start in range(len(words) - size + 1):
            yield words[start:start + size]


def find_identifier(content: DocumentContent, value: str) -> Located | None:
    """Finds a value by its letters and digits, across adjacent words if necessary."""
    target = normalize_identifier(value)
    if not target:
        return None
    for line in content.lines:
        words = [word for cell in line.cells for word in cell.words]
        for start in range(len(words)):
            joined = ""
            for end in range(start, min(start + 10, len(words))):
                joined += normalize_identifier(words[end].text)
                if joined == target:
                    return Located(words[start:end + 1])
                if not target.startswith(joined):
                    break
    return None


def find_name(content: DocumentContent, value: str) -> Located | None:
    exact = find_identifier(content, value)
    if exact:
        return exact
    target = normalize_vendor_name(value)
    for size in range(1, 9):
        for window in _windows(content, size):
            if normalize_vendor_name(" ".join(word.text for word in window)) == target:
                return Located(window)
    return None


def find_amount(content: DocumentContent, value: Decimal, last: bool = False) -> Located | None:
    matches = []
    for size in (1, 2):
        for window in _windows(content, size):
            text = "".join(word.text for word in window)
            if parse_amount(text) == value:
                matches.append(Located(window))
        if matches:
            break
    if not matches:
        return None
    return matches[-1] if last else matches[0]


def find_date(content: DocumentContent, value: date) -> Located | None:
    for size in (1, 2, 3):
        for window in _windows(content, size):
            text = " ".join(word.text for word in window)
            for order in ("dmy", "mdy"):
                parsed, _ = parse_date(text, order)
                if parsed == value:
                    return Located(window)
    return None


def _find_currency(content: DocumentContent, code: str) -> Located | None:
    symbols = {"INR": ("Rs.", "Rs", "₹"), "USD": ("$",), "EUR": ("€",)}.get(code, ())
    found = find_identifier(content, code)
    if found:
        return found
    for word in (w for line in content.lines for cell in line.cells for w in cell.words):
        if any(symbol in word.text for symbol in symbols):
            return Located([word])
    return None


def _row_for(line_total: Decimal, content: DocumentContent, used: set[int]) -> TextLine | None:
    for index, line in enumerate(content.lines):
        if index in used:
            continue
        if any(parse_amount(cell.text) == line_total for cell in line.cells):
            used.add(index)
            return line
    return None


def build_evidence(data: ExtractedInvoice, content: DocumentContent) -> dict[str, FieldEvidence]:
    evidence: dict[str, FieldEvidence] = {}

    def record(name: str, value, finder):
        if value is None or value == "":
            evidence[name] = FieldEvidence(status="missing")
        else:
            evidence[name] = _evidence(finder(content, value), content)

    record("vendor_name", data.vendor_name, find_name)
    record("vendor_tax_id", data.vendor_tax_id, find_identifier)
    record("invoice_number", data.invoice_number, find_identifier)
    record("invoice_date", data.invoice_date, find_date)
    record("due_date", data.due_date, find_date)
    record("po_reference", data.po_reference, find_identifier)
    record("currency", data.currency, _find_currency)
    record("subtotal", data.subtotal, lambda c, v: find_amount(c, v, last=True))
    record("total", data.total, lambda c, v: find_amount(c, v, last=True))

    if data.tax_total is None:
        evidence["tax_total"] = FieldEvidence(status="missing")
    else:
        # A tax total may be a sum of printed parts, such as CGST plus SGST.
        direct = find_amount(content, data.tax_total, last=True)
        parts = [find_amount(content, tax.amount, last=True) for tax in data.tax_lines if tax.amount is not None]
        if direct is None and parts and all(parts):
            direct = parts[0]
        evidence["tax_total"] = _evidence(direct, content)

    used: set[int] = set()
    for line in data.line_items:
        key = f"line_items.{line.line_no}"
        if line.line_total is None:
            evidence[key] = FieldEvidence(status="missing")
            continue
        row = _row_for(line.line_total, content, used)
        if row is None:
            evidence[key] = FieldEvidence(status="not_found")
        else:
            evidence[key] = _evidence(Located([w for cell in row.cells for w in cell.words]), content)
    return evidence


def reconciles(data: ExtractedInvoice) -> dict[str, bool | None]:
    """Whether the invoice's own numbers agree with each other. None means not checkable."""
    lines_total = None
    if data.line_items and all(line.line_total is not None for line in data.line_items):
        lines_total = sum((line.line_total for line in data.line_items), Decimal("0"))

    lines_ok = None
    if lines_total is not None:
        reference = data.subtotal
        if reference is None and data.tax_inclusive:
            reference = data.total
        if reference is not None:
            lines_ok = abs(lines_total - reference) <= ROUNDING_ALLOWANCE

    total_ok = None
    if data.total is not None:
        if data.tax_inclusive:
            if lines_total is not None:
                total_ok = abs(lines_total - data.total) <= ROUNDING_ALLOWANCE
        elif data.subtotal is not None:
            tax = data.tax_total or Decimal("0")
            total_ok = abs(data.subtotal + tax - data.total) <= ROUNDING_ALLOWANCE
    return {"lines_to_subtotal": lines_ok, "subtotal_tax_to_total": total_ok}


def evidence_score(
    data: ExtractedInvoice, evidence: dict[str, FieldEvidence], content: DocumentContent
) -> tuple[int, list[dict]]:
    """A 0 to 100 summary with each deduction listed, so the number explains itself."""
    deductions: list[dict] = []

    def deduct(points: int, reason: str):
        deductions.append({"points": points, "reason": reason})

    for name, label in CRITICAL_FIELDS.items():
        status = evidence[name].status
        if status == "missing":
            deduct(25, f"{label} is missing")
        elif status == "not_found":
            deduct(25, f"{label} could not be found on the page")
        elif status == "weak":
            deduct(10, f"{label} was read with low OCR confidence")
    for name, label in IMPORTANT_FIELDS.items():
        # A tax-inclusive invoice has no subtotal to print, so its absence is normal.
        if name == "subtotal" and data.tax_inclusive:
            continue
        status = evidence[name].status
        if status == "missing":
            deduct(8, f"{label} is missing")
        elif status == "not_found":
            deduct(15, f"{label} could not be found on the page")
        elif status == "weak":
            deduct(5, f"{label} was read with low OCR confidence")

    if not data.line_items:
        deduct(15, "No line items were read")
    elif any(line.line_total is None for line in data.line_items):
        deduct(8, "A line item has no amount")

    checks = reconciles(data)
    if checks["lines_to_subtotal"] is False:
        deduct(15, "Line items do not add up to the subtotal")
    if checks["subtotal_tax_to_total"] is False:
        deduct(15, "Subtotal and tax do not add up to the total")
    if content.method == "ocr":
        deduct(2, "Read by OCR rather than from a text layer")

    score = max(0, 100 - sum(item["points"] for item in deductions))
    return score, deductions


def band(score: int) -> str:
    if score >= 85:
        return "high"
    if score >= 60:
        return "medium"
    return "low"
