"""Deterministic invoice parser. No AI is involved.

Used when Gemini is not configured or not available. It reads labels and table
structure from word positions, so it copes with varied layouts, but it is a
heuristic: anything it cannot find stays empty and the rules route the invoice to
a person. It is always labelled as local extraction and never presented as AI.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from ..config import BUYER_NAME, BUYER_TAX_ID
from .document import Cell, DocumentContent, TextLine
from .normalize import last_amount, normalize_identifier, parse_amount, parse_date
from .schema import ExtractedInvoice, ExtractedLine, TaxLine

LABELS = {
    "invoice_number": re.compile(
        r"(?i)^\W*(?:tax\s+)?(?:invoice|inv\.?|bill|document)\s*(?:no\.?|number|num\.?|#|ref\.?)\W*"
    ),
    "invoice_date": re.compile(
        r"(?i)^\W*(?:invoice\s+date|inv\.?\s+date|issue\s+date|date\s+of\s+issue|bill\s+date|dated|date)\b\W*"
    ),
    "due_date": re.compile(
        r"(?i)^\W*(?:due\s+date|payment\s+due(?:\s+by)?|due\s+on|due\s+by|payable\s+by|pay\s+by|due)\b\W*"
    ),
    "po_reference": re.compile(
        r"(?i)^\W*(?:p\.?\s*o\.?\s*(?:no\.?|number|num\.?|#|ref\.?)|purchase\s+order(?:\s+(?:no\.?|number|ref\.?))?"
        r"|(?:your\s+)?order\s+ref\.?|customer\s+po|po)\W*"
    ),
}
ANY_LABEL = re.compile(
    r"(?i)^\W*(?:(?:tax\s+)?invoice\s*(?:no|number|#|date)|issue\s+date|payment\s+due|due\s+date"
    r"|purchase\s+order|p\.?o\.?\s*(?:no|number|#|ref)|bill\s*no|dated?\b|currency|order\s+ref|customer\s+po)"
)
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9/\-_.]*")
PO_ANYWHERE = re.compile(r"(?i)\bP\.?O\.?[\s\-/#:]*\d{2,4}[\-/]?\d{2,}\b")
TAX_IDS = [
    re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z][A-Z0-9]\b"),
    re.compile(r"\bDE\d{9}\b"),
    re.compile(r"\b\d{2}-\d{7}\b"),
]

SUBTOTAL = re.compile(
    r"(?i)^\W*(?:sub\s*-?\s*total|taxable\s+(?:value|amount)|net\s+(?:amount|total|value)"
    r"|total\s+before\s+tax|total\s+excl)"
)
TAX_LINE = re.compile(
    r"(?i)^\W*(?:cgst|sgst|utgst|igst|gst|vat|sales\s+tax|tax)\b(?!\s*(?:id|no|invoice|number|reg))"
)
INCLUDED_TAX = re.compile(r"(?i)^\W*(?:includes|including|incl\.?)\s+(?:gst|vat|tax)")
TOTAL = re.compile(
    r"(?i)^\W*(?:grand\s+total|invoice\s+total|total\s+due|total\s+amount|amount\s+due"
    r"|balance\s+due|total\s+payable|amount\s+payable|net\s+payable|total)\b"
)
RATE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
SKU = re.compile(r"^[A-Z0-9]{2,}(?:-[A-Z0-9]+)+$")

COLUMN_ROLES = [
    # OCR routinely reads the l in "Sl" as I or 1.
    ("no", re.compile(r"(?i)^(?:#|s[li1|]\.?|s\.?\s*no\.?|sr\.?|pos\.?|no\.?)$")),
    ("sku", re.compile(r"(?i)^(?:item\s*code|sku|art\.?\s*no\.?|product\s*code|code|part\s*no\.?)$")),
    ("hsn", re.compile(r"(?i)^(?:hsn|sac|hsn\s*/\s*sac)(?:\s*code)?$")),
    ("description", re.compile(r"(?i)^(?:description|particulars|details|services?|products?|goods|item\s*description)")),
    ("quantity", re.compile(r"(?i)^(?:qty|quantity|hours|hrs|units|nos\.?)\.?$")),
    ("price", re.compile(r"(?i)^(?:unit\s*price|unit\s*cost|unit\s*rate|price|rate)\b")),
    ("amount", re.compile(r"(?i)^(?:amount|amt\.?|line\s*total|total|value)\b")),
    ("item", re.compile(r"(?i)^items?$")),
]

COMPANY_MARKERS = re.compile(
    r"(?i)\b(?:pvt|private|ltd|limited|llp|inc|llc|gmbh|corp|corporation|company|co\.|industries|services|solutions)\b"
)
NOT_A_VENDOR = re.compile(
    r"(?i)^\W*(?:tax\s+invoice|invoice|proforma|bill\s+to|billed\s+to|client|buyer|ship\s+to|invoice\s+to)\b"
)
BUYER_BLOCK = re.compile(r"(?i)^\W*(?:bill(?:ed)?\s+to|invoice\s+to|client|buyer|customer|ship\s+to|sold\s+to)\b")


@dataclass
class Column:
    role: str
    x0: float
    x1: float


def _usable_identifier(value: str | None) -> str | None:
    """Keeps the first token that looks like a reference. Stray OCR marks do not count."""
    if not value:
        return None
    for match in IDENTIFIER.finditer(value):
        token = match.group(0).rstrip(".-/")
        if sum(char.isdigit() for char in token) >= 2:
            return token
    return None


class Parser:
    def __init__(self, document: DocumentContent):
        self.document = document
        self.lines = document.lines
        self.cells = [cell for line in self.lines for cell in line.cells]
        self.uncertain: list[str] = []

    def _value_for(self, label: re.Pattern) -> str | None:
        """Finds a labelled value: after the label, in the next cell, or below it."""
        for index, line in enumerate(self.lines):
            for position, cell in enumerate(line.cells):
                match = label.search(cell.text)
                if not match:
                    continue
                inline = cell.text[match.end():].strip(" :.-#\t")
                if inline:
                    return inline
                following = line.cells[position + 1:position + 2]
                if following and not ANY_LABEL.search(following[0].text):
                    if following[0].x0 - cell.x1 < 280:
                        return following[0].text
                    continue
                below = self._cell_below(index, cell)
                if below is not None:
                    return below.text
                # A label with nothing beside or beneath it: the value is unreadable.
                return None
        return None

    def _cell_below(self, line_index: int, cell: Cell) -> Cell | None:
        for line in self.lines[line_index + 1:line_index + 3]:
            if line.page != cell.page or line.y0 - cell.y1 > 22:
                break
            for candidate in line.cells:
                overlaps = candidate.x0 < cell.x1 + 4 and candidate.x1 > cell.x0 - 4
                if overlaps and not ANY_LABEL.search(candidate.text):
                    return candidate
        return None

    def _date_order(self) -> str:
        """US vendors write month first; almost everyone else on these invoices does not."""
        text = self.document.text
        return "mdy" if re.search(r"\$|\bUSD\b|\bUnited States\b", text) else "dmy"

    def _date(self, field_name: str):
        raw = self._value_for(LABELS[field_name])
        value, ambiguous = parse_date(raw, self._date_order())
        if ambiguous:
            self.uncertain.append(field_name)
        return value

    def _buyer_region(self) -> list[Cell]:
        """Cells in the Bill To block, which must never be mistaken for the vendor."""
        region: list[Cell] = []
        for line_index, line in enumerate(self.lines):
            for cell in line.cells:
                if not BUYER_BLOCK.search(cell.text):
                    continue
                region.append(cell)
                for later in self.lines[line_index + 1:line_index + 8]:
                    if later.page != cell.page or later.y0 - cell.y1 > 95:
                        break
                    for candidate in later.cells:
                        if abs(candidate.x0 - cell.x0) < 12:
                            region.append(candidate)
        return region

    def _vendor_name(self) -> str | None:
        buyer = {id(cell) for cell in self._buyer_region()}
        page_height = self.document.page_sizes[0][1]
        best, best_score = None, 0.0
        for cell in self.cells:
            if cell.page != 0 or id(cell) in buyer or cell.y0 > page_height * 0.3:
                continue
            text = cell.text.strip()
            if len(text) < 4 or NOT_A_VENDOR.search(text) or "@" in text or ":" in text:
                continue
            if BUYER_NAME.lower() in text.lower() or not re.search(r"[A-Za-z]{3}", text):
                continue
            if sum(char.isdigit() for char in text) > 3:
                continue
            score = cell.height + (6.0 if COMPANY_MARKERS.search(text) else 0.0)
            score -= cell.y0 / page_height
            if score > best_score:
                best, best_score = text, score
        return best

    def _vendor_tax_id(self) -> str | None:
        buyer = normalize_identifier(BUYER_TAX_ID)
        for line in self.lines:
            for pattern in TAX_IDS:
                for match in pattern.finditer(line.text):
                    if normalize_identifier(match.group(0)) != buyer:
                        return match.group(0)
        return None

    def _buyer_name(self) -> str | None:
        for index, line in enumerate(self.lines):
            for cell in line.cells:
                if BUYER_BLOCK.search(cell.text):
                    below = self._cell_below(index, cell)
                    if below is not None:
                        return below.text
        return None

    def _po_reference(self) -> str | None:
        raw = self._value_for(LABELS["po_reference"])
        value = _usable_identifier(raw)
        if value:
            return value
        match = PO_ANYWHERE.search(self.document.text)
        return match.group(0) if match else None

    def _currency(self) -> str | None:
        text = self.document.text
        labelled = re.search(r"(?i)\bcurrency\s*:?\s*([A-Z]{3})\b", text)
        if labelled:
            return labelled.group(1).upper()
        for line in reversed(self.lines):
            if TOTAL.search(line.text):
                code = _currency_on(line.text)
                if code:
                    return code
        return _currency_on(text)

    def _table_columns(self, line: TextLine) -> list[Column] | None:
        columns: list[Column] = []
        for cell in line.cells:
            for role, pattern in COLUMN_ROLES:
                if pattern.search(cell.text.strip()):
                    columns.append(Column(role, cell.x0, cell.x1))
                    break
        roles = {column.role for column in columns}
        if "item" in roles:
            replacement = "sku" if "description" in roles else "description"
            for column in columns:
                if column.role == "item":
                    column.role = replacement
            roles = {column.role for column in columns}
        if {"description", "quantity"} <= roles and roles & {"amount", "price"}:
            return columns
        return None

    @staticmethod
    def _assign(cell: Cell, columns: list[Column]) -> Column:
        """A cell belongs to the column it aligns with, on either its left or right edge."""
        return min(columns, key=lambda c: min(abs(cell.x0 - c.x0), abs(cell.x1 - c.x1)))

    def _line_items(self) -> tuple[list[ExtractedLine], int | None]:
        items: list[ExtractedLine] = []
        table_end: int | None = None
        index = 0
        while index < len(self.lines):
            columns = self._table_columns(self.lines[index])
            index += 1
            if columns is None:
                continue
            while index < len(self.lines):
                line = self.lines[index]
                if self._ends_table(line):
                    break
                self._read_row(line, columns, items)
                index += 1
            table_end = index
        return items, table_end

    @staticmethod
    def _ends_table(line: TextLine) -> bool:
        first = line.cells[0].text
        whole = line.text
        return any(p.search(first) or p.search(whole) for p in (SUBTOTAL, TOTAL, TAX_LINE, INCLUDED_TAX))

    def _read_row(self, line: TextLine, columns: list[Column], items: list[ExtractedLine]) -> None:
        row: dict[str, str] = {}
        for cell in line.cells:
            role = self._assign(cell, columns).role
            row[role] = f"{row[role]} {cell.text}".strip() if role in row else cell.text
        amount = parse_amount(row.get("amount"))
        price = parse_amount(row.get("price"))
        quantity = parse_amount(row.get("quantity"))
        if amount is None and price is None and quantity is None:
            # No numbers: this is a wrapped description or a SKU printed beneath it.
            if items:
                extra = (row.get("description") or row.get("sku") or "").strip()
                if SKU.fullmatch(extra) and items[-1].sku is None:
                    items[-1].sku = extra
                elif extra:
                    items[-1].description = f"{items[-1].description or ''} {extra}".strip()
            return
        items.append(ExtractedLine(
            line_no=len(items) + 1,
            description=row.get("description"),
            sku=row.get("sku"),
            quantity=quantity,
            unit_price=price,
            line_total=amount,
        ))

    def _totals(self, start: int | None):
        subtotal = tax_total = total = None
        tax_lines: list[TaxLine] = []
        inclusive = None
        for line in self.lines[start or 0:]:
            text = line.text
            if INCLUDED_TAX.search(text):
                inclusive = True
                rate = RATE.search(text)
                amount = last_amount(text)
                tax_lines.append(TaxLine(
                    label=line.cells[0].text.split(":")[0].strip(),
                    rate_pct=Decimal(rate.group(1)) if rate else None,
                    amount=amount,
                ))
            elif SUBTOTAL.search(text):
                subtotal = last_amount(text)
            elif TAX_LINE.search(text):
                rate = RATE.search(text)
                tax_lines.append(TaxLine(
                    label=line.cells[0].text.strip(),
                    rate_pct=Decimal(rate.group(1)) if rate else None,
                    amount=last_amount(text),
                ))
            elif TOTAL.search(text):
                amount = last_amount(text)
                if amount is not None:
                    total = amount
                if re.search(r"(?i)\bincl", text):
                    inclusive = True
        amounts = [tax.amount for tax in tax_lines if tax.amount is not None]
        if amounts:
            tax_total = sum(amounts, Decimal("0"))
        return subtotal, tax_lines, tax_total, total, inclusive

    def parse(self) -> ExtractedInvoice:
        items, table_end = self._line_items()
        subtotal, tax_lines, tax_total, total, inclusive = self._totals(table_end)
        return ExtractedInvoice(
            vendor_name=self._vendor_name(),
            vendor_tax_id=self._vendor_tax_id(),
            buyer_name=self._buyer_name(),
            invoice_number=_usable_identifier(self._value_for(LABELS["invoice_number"])),
            invoice_date=self._date("invoice_date"),
            due_date=self._date("due_date"),
            po_reference=self._po_reference(),
            currency=self._currency(),
            tax_inclusive=inclusive,
            line_items=items,
            subtotal=subtotal,
            tax_lines=tax_lines,
            tax_total=tax_total,
            total=total,
            uncertain_fields=sorted(set(self.uncertain)),
        )


def _currency_on(text: str) -> str | None:
    match = re.search(r"\b(INR|USD|EUR|GBP|SGD|AED)\b", text)
    if match:
        return match.group(1)
    if re.search(r"₹|\bRs\.?\s*\d", text):
        return "INR"
    if "€" in text:
        return "EUR"
    if "$" in text:
        return "USD"
    return None


def parse_invoice(document: DocumentContent) -> ExtractedInvoice:
    return Parser(document).parse()
