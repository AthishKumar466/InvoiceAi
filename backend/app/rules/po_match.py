"""Purchase order matching: find the PO, check it can be billed, match the lines."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import combinations

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..extraction.normalize import fold_ocr_confusions, normalize_identifier, normalize_content
from ..extraction.schema import ExtractedInvoice, ExtractedLine, FieldEvidence
from ..models import POLineItem, PurchaseOrder, Vendor
from .types import INFO, PASS, REJECT, REVIEW, SKIPPED, RuleResult, fmt, money

STAGE = "po_matching"
GOOD_DESCRIPTION = 85
WEAK_DESCRIPTION = 65
BUNDLE_WORDS = re.compile(r"(?i)\b(as per po|consolidated|bundled|lump\s*sum|all[- ]inclusive|combined)\b")


@dataclass
class LineMatch:
    line: ExtractedLine
    po_line: POLineItem | None
    status: str
    score: int
    method: str | None = None


@dataclass
class PoMatch:
    po: PurchaseOrder | None = None
    method: str = "none"
    line_matches: list[LineMatch] = field(default_factory=list)
    # full, partial, bundled_full, bundled_partial or none
    coverage: str = "none"
    bundled_po_lines: list[POLineItem] = field(default_factory=list)

    @property
    def confirmed_reference(self) -> bool:
        return self.method == "exact"


def remaining_quantity(line: POLineItem) -> Decimal:
    return line.quantity - line.consumed_quantity


def remaining_amount(line: POLineItem) -> Decimal:
    return line.line_total - line.consumed_amount


def net_line_amount(line: ExtractedLine, data: ExtractedInvoice, tax_rate: Decimal) -> Decimal | None:
    """Line value before tax. Tax-inclusive invoices are converted so that they compare
    like for like with PO prices, which are always pre-tax."""
    if line.line_total is None:
        return None
    if data.tax_inclusive:
        return money(line.line_total / (1 + tax_rate / 100))
    return line.line_total


def net_unit_price(line: ExtractedLine, data: ExtractedInvoice, tax_rate: Decimal) -> Decimal | None:
    if line.unit_price is None:
        return None
    if data.tax_inclusive:
        return money(line.unit_price / (1 + tax_rate / 100))
    return line.unit_price


def match_lines(lines: list[ExtractedLine], po_lines: list[POLineItem]) -> list[LineMatch]:
    """Pairs invoice lines to PO lines, best pairs first, each PO line used at most once."""
    pairs = []
    for line in lines:
        sku = normalize_identifier(line.sku)
        description = normalize_content(line.description or "")
        for po_line in po_lines:
            if sku and sku == normalize_identifier(po_line.sku):
                pairs.append((100, 1, line.line_no, po_line, "sku"))
            elif description:
                score = round(fuzz.token_set_ratio(description, normalize_content(po_line.description)))
                if score >= WEAK_DESCRIPTION:
                    pairs.append((score, 0, line.line_no, po_line, "description"))
    pairs.sort(key=lambda pair: (pair[0], pair[1]), reverse=True)

    taken_lines: dict[int, tuple] = {}
    taken_po: set[int] = set()
    for score, _, line_no, po_line, method in pairs:
        if line_no in taken_lines or po_line.id in taken_po:
            continue
        taken_lines[line_no] = (po_line, score, method)
        taken_po.add(po_line.id)

    results = []
    for line in lines:
        if line.line_no in taken_lines:
            po_line, score, method = taken_lines[line.line_no]
            status = "matched" if score >= GOOD_DESCRIPTION else "weak"
            results.append(LineMatch(line, po_line, status, score, method))
        else:
            results.append(LineMatch(line, None, "unmatched", 0))
    return results


def _bundled_coverage(data: ExtractedInvoice, po: PurchaseOrder) -> tuple[str, list[POLineItem]] | None:
    """Recognises one lump-sum line standing in for several PO lines.

    If it equals everything left on the PO, the value is fully accounted for. If it
    equals some subset of the lines, the arithmetic is plausible but cannot show what
    was actually delivered, so a person decides.
    """
    if len(data.line_items) != 1:
        return None
    line = data.line_items[0]
    net = net_line_amount(line, data, po.tax_rate_pct)
    if net is None:
        return None
    open_lines = [item for item in po.line_items if remaining_amount(item) > 0]
    if not open_lines:
        return None
    tolerance = po.tolerance_pct / 100
    remaining = sum((remaining_amount(item) for item in open_lines), Decimal("0"))
    if remaining and abs(net - remaining) / remaining <= tolerance:
        return "bundled_full", open_lines
    for size in range(2, len(open_lines)):
        for subset in combinations(open_lines, size):
            value = sum((remaining_amount(item) for item in subset), Decimal("0"))
            if value and abs(net - value) / value <= tolerance:
                return "bundled_partial", list(subset)
    return None


def _coverage(matches: list[LineMatch]) -> str:
    if not matches:
        return "none"
    if all(match.status == "matched" for match in matches):
        return "full"
    if any(match.status != "unmatched" for match in matches):
        return "partial"
    return "none"


def _find_po(session: Session, reference: str | None, vendor: Vendor | None, dataset_id: int | None):
    """Returns (po, method). Exact comes first; OCR-folded matching is limited to the
    vendor's own POs so it can never jump to another vendor's order. Only the invoice's
    own dataset is searched: another company's PO with the same number is not this one."""
    normalized = normalize_identifier(reference)
    if not normalized:
        return None, "missing"
    query = select(PurchaseOrder).options(selectinload(PurchaseOrder.line_items))
    if dataset_id is not None:
        query = query.where(PurchaseOrder.dataset_id == dataset_id)
    po = session.scalar(query.where(PurchaseOrder.po_number_normalized == normalized))
    if po is not None:
        return po, "exact"
    if vendor is not None:
        folded = fold_ocr_confusions(normalized)
        for candidate in session.scalars(query.where(PurchaseOrder.vendor_id == vendor.id)):
            if fold_ocr_confusions(candidate.po_number_normalized) == folded:
                return candidate, "ocr_folded"
    return None, "not_found"


def _implied_po(session: Session, data: ExtractedInvoice, vendor: Vendor | None) -> PurchaseOrder | None:
    """With no usable reference, looks for one open PO from this vendor that fits.

    The result is only a suggestion. Any tie means no suggestion at all.
    """
    if vendor is None or not data.line_items:
        return None
    query = (
        select(PurchaseOrder)
        .options(selectinload(PurchaseOrder.line_items))
        .where(PurchaseOrder.vendor_id == vendor.id, PurchaseOrder.status == "approved")
    )
    fits = []
    for po in session.scalars(query):
        matches = match_lines(data.line_items, po.line_items)
        if all(m.status == "matched" and remaining_quantity(m.po_line) > 0 for m in matches):
            fits.append(po)
    return fits[0] if len(fits) == 1 else None


def match_purchase_order(
    session: Session,
    data: ExtractedInvoice,
    vendor: Vendor | None,
    evidence: dict[str, FieldEvidence],
    dataset_id: int | None = None,
) -> tuple[PoMatch, list[RuleResult]]:
    po, method = _find_po(session, data.po_reference, vendor, dataset_id)
    rules = []
    if po is None:
        implied = _implied_po(session, data, vendor)
        if implied is not None:
            po, method = implied, "implied"
    result = PoMatch(po=po, method=method)
    rules.append(_reference_rule(result, data))
    if po is None:
        for code, name in (("PO-002", "PO belongs to vendor"), ("PO-003", "PO approval status"),
                           ("PO-004", "PO validity"), ("PO-005", "Currency"), ("PO-006", "Line item matching")):
            rules.append(RuleResult(code, name, STAGE, SKIPPED, "Not checked, because no PO was identified."))
        return result, rules

    result.line_matches = match_lines(data.line_items, po.line_items)
    result.coverage = _coverage(result.line_matches)
    if result.coverage != "full":
        bundled = _bundled_coverage(data, po)
        if bundled is not None:
            result.coverage, result.bundled_po_lines = bundled

    rules.append(_vendor_rule(po, vendor))
    rules.append(_status_rule(po, result, evidence))
    rules.append(_validity_rule(po, data))
    rules.append(_currency_rule(po, vendor, data))
    rules.append(_line_rule(result, po))
    return result, rules


def _reference_rule(result: PoMatch, data: ExtractedInvoice) -> RuleResult:
    code, name = "PO-001", "PO reference"
    reference = data.po_reference
    details = {"invoice_reference": reference, "method": result.method}
    if result.po is not None:
        details["po_number"] = result.po.po_number
    if result.method == "exact":
        return RuleResult(code, name, STAGE, PASS, f"Reference matches {result.po.po_number} exactly.", details)
    if result.method == "ocr_folded":
        return RuleResult(code, name, STAGE, REVIEW,
                          f"\"{reference}\" only matches {result.po.po_number} after allowing for common OCR "
                          "misreads. Please confirm.", details)
    if result.method == "implied":
        return RuleResult(code, name, STAGE, REVIEW,
                          f"The invoice has no usable PO reference, but its lines fit {result.po.po_number}, the "
                          "only open PO from this vendor that matches. This is a suggestion and needs confirming.",
                          details)
    if result.method == "missing":
        return RuleResult(code, name, STAGE, REVIEW,
                          "The invoice has no PO reference and no open PO clearly fits it.", details)
    return RuleResult(code, name, STAGE, REVIEW,
                      f"PO reference \"{reference}\" does not exist in the procurement system.", details)


def _vendor_rule(po: PurchaseOrder, vendor: Vendor | None) -> RuleResult:
    code, name = "PO-002", "PO belongs to vendor"
    details = {"po_vendor": po.vendor_id, "invoice_vendor": vendor.id if vendor else None}
    if vendor is None:
        owner = po.vendor.name
        return RuleResult(code, name, STAGE, REVIEW,
                          f"{po.po_number} belongs to {owner}, but this invoice's vendor is unverified.", details)
    if po.vendor_id != vendor.id:
        return RuleResult(code, name, STAGE, REVIEW,
                          f"{po.po_number} was raised for {po.vendor.name}, not {vendor.name}.", details)
    return RuleResult(code, name, STAGE, PASS, f"{po.po_number} was raised for {vendor.name}.", details)


def _status_rule(po: PurchaseOrder, result: PoMatch, evidence: dict[str, FieldEvidence]) -> RuleResult:
    code, name = "PO-003", "PO approval status"
    details = {"po_status": po.status}
    if po.status == "approved":
        return RuleResult(code, name, STAGE, PASS, f"{po.po_number} is approved.", details)
    if po.status == "cancelled":
        reference_found = evidence.get("po_reference", FieldEvidence(status="missing")).status == "verified"
        if result.method == "exact" and reference_found:
            return RuleResult(code, name, STAGE, REJECT,
                              f"{po.po_number} has been cancelled and cannot be billed.", details)
        return RuleResult(code, name, STAGE, REVIEW,
                          f"{po.po_number} is cancelled, but the link to it is not certain.", details)
    label = {"pending_approval": "still awaiting approval", "closed": "closed"}.get(po.status, po.status)
    return RuleResult(code, name, STAGE, REVIEW, f"{po.po_number} is {label}.", details)


def _validity_rule(po: PurchaseOrder, data: ExtractedInvoice) -> RuleResult:
    code, name = "PO-004", "PO validity"
    details = {
        "invoice_date": data.invoice_date.isoformat() if data.invoice_date else None,
        "po_date": po.po_date.isoformat(),
        "valid_until": po.valid_until.isoformat(),
    }
    if data.invoice_date is None:
        return RuleResult(code, name, STAGE, SKIPPED, "Not checked, because the invoice date is unknown.", details)
    if data.invoice_date < po.po_date:
        return RuleResult(code, name, STAGE, REVIEW,
                          f"The invoice is dated {data.invoice_date:%d %b %Y}, before {po.po_number} was raised on "
                          f"{po.po_date:%d %b %Y}.", details)
    if data.invoice_date > po.valid_until:
        return RuleResult(code, name, STAGE, REVIEW,
                          f"The invoice is dated {data.invoice_date:%d %b %Y}, after {po.po_number} expired on "
                          f"{po.valid_until:%d %b %Y}.", details)
    return RuleResult(code, name, STAGE, PASS, f"The invoice date falls within {po.po_number}'s validity.", details)


def _currency_rule(po: PurchaseOrder, vendor: Vendor | None, data: ExtractedInvoice) -> RuleResult:
    code, name = "PO-005", "Currency"
    details = {"invoice_currency": data.currency, "po_currency": po.currency,
               "vendor_currencies": vendor.allowed_currencies if vendor else None}
    if not data.currency:
        return RuleResult(code, name, STAGE, SKIPPED, "Not checked, because the currency is unknown.", details)
    if data.currency != po.currency:
        allowed = ""
        if vendor is not None and data.currency not in vendor.allowed_currencies:
            allowed = f" {vendor.name} is not permitted to bill in {data.currency}."
        return RuleResult(code, name, STAGE, REVIEW,
                          f"The invoice is in {data.currency} but {po.po_number} is in {po.currency}.{allowed}", details)
    if vendor is not None and data.currency not in vendor.allowed_currencies:
        return RuleResult(code, name, STAGE, REVIEW,
                          f"{vendor.name} is not permitted to bill in {data.currency}.", details)
    return RuleResult(code, name, STAGE, PASS, f"{data.currency} agrees with the PO and vendor record.", details)


def _line_rule(result: PoMatch, po: PurchaseOrder) -> RuleResult:
    code, name = "PO-006", "Line item matching"
    rows = [
        {"invoice_line": m.line.line_no, "description": m.line.description, "status": m.status,
         "score": m.score, "method": m.method,
         "po_line": m.po_line.line_no if m.po_line else None,
         "po_description": m.po_line.description if m.po_line else None}
        for m in result.line_matches
    ]
    details = {"coverage": result.coverage, "lines": rows}
    total = len(result.line_matches)
    if result.coverage == "full":
        matched = "The invoice line" if total == 1 else f"All {total} invoice lines"
        return RuleResult(code, name, STAGE, PASS, f"{matched} matched {po.po_number}.", details)
    if result.coverage == "bundled_full":
        value = sum((remaining_amount(item) for item in result.bundled_po_lines), Decimal("0"))
        return RuleResult(code, name, STAGE, INFO,
                          f"One lump-sum line stands for all {len(result.bundled_po_lines)} open PO lines and ties to "
                          f"the remaining balance of {fmt(value, po.currency)}.", details)
    if result.coverage == "bundled_partial":
        names = ", ".join(str(item.line_no) for item in result.bundled_po_lines)
        return RuleResult(code, name, STAGE, REVIEW,
                          f"One lump-sum line equals PO lines {names}, but the invoice does not show what was "
                          "delivered, so it cannot be confirmed automatically.", details)
    unmatched = [m for m in result.line_matches if m.status == "unmatched"]
    weak = [m for m in result.line_matches if m.status == "weak"]
    parts = []
    if unmatched:
        names = "; ".join(f"line {m.line.line_no} ({m.line.description or 'no description'})" for m in unmatched)
        parts.append(f"not on {po.po_number}: {names}")
    if weak:
        names = "; ".join(f"line {m.line.line_no} ({m.score}% similar)" for m in weak)
        parts.append(f"unclear match: {names}")
    matched = total - len(unmatched) - len(weak)
    return RuleResult(code, name, STAGE, REVIEW,
                      f"{matched} of {total} lines matched. Items {'; '.join(parts)}.", details)
