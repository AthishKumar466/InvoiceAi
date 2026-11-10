"""Shared types for the rules engine."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

PASS, INFO, REVIEW, REJECT, SKIPPED = "pass", "info", "review", "reject", "skipped"

STAGES = [
    ("file_validation", "File validation"),
    ("pdf_extraction", "PDF text extraction"),
    ("ocr", "OCR fallback"),
    ("field_extraction", "Field extraction"),
    ("vendor_verification", "Vendor verification"),
    ("po_matching", "Purchase order matching"),
    ("duplicate_detection", "Duplicate detection"),
    ("financial_validation", "Financial validation"),
    ("decision", "Decision"),
]

CENT = Decimal("0.01")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def pct(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def fmt(value: Decimal | None, currency: str | None = None) -> str:
    """Grouped for reading in messages, in the invoice's own currency."""
    if value is None:
        return "not available"
    text = f"{value:,.2f}"
    return f"{currency} {text}" if currency else text


def trim(value: Decimal) -> str:
    """12.50 becomes 12.5 and 3.00 becomes 3, for quantities and percentages."""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


@dataclass
class RuleResult:
    code: str
    name: str
    stage: str
    outcome: str
    message: str
    evidence: dict[str, Any] | None = None
    calculation: dict[str, Any] | None = None

    @property
    def blocking(self) -> bool:
        return self.outcome in (REVIEW, REJECT)


@dataclass
class AllocationLine:
    po_line_id: int
    quantity: Decimal
    amount: Decimal


@dataclass
class AllocationPlan:
    po_id: int
    amount: Decimal
    lines: list[AllocationLine] = field(default_factory=list)
