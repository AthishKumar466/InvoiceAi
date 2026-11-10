"""Procurement CSV import, validated in full before anything is written.

The same validation runs for preview and for commit, and the commit happens in one
transaction, so a bad file can never leave the procurement data half changed.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .extraction.normalize import normalize_identifier, normalize_vendor_name
from .models import POLineItem, PurchaseOrder, Vendor

MAX_ROWS = 2_000

TEMPLATES = {
    "vendors": {
        "columns": ["vendor_id", "name", "tax_id", "address", "country", "allowed_currencies",
                    "status", "payment_terms_days", "contact_email"],
        "sample": [["VEN-101", "Example Supplies Pvt. Ltd.", "29DEMOA0101A1Z1", "12 Sample Road, Bengaluru",
                    "IN", "INR|USD", "approved", "30", "accounts@example.example"]],
    },
    "purchase_orders": {
        "columns": ["po_number", "vendor_id", "po_date", "valid_until", "status", "currency",
                    "approved_amount", "tax_rate_pct", "tolerance_pct", "department", "description"],
        "sample": [["PO-2026-0901", "VEN-001", "2026-11-01", "2027-03-31", "approved", "INR",
                    "57000.00", "18", "2", "Administration", "Sample purchase order"]],
    },
    "po_line_items": {
        "columns": ["po_number", "line_no", "sku", "description", "unit", "quantity", "unit_price"],
        "sample": [["PO-2026-0901", "1", "BL-PAP-A4", "A4 copier paper 75 GSM, ream of 500", "ream", "200", "285.00"]],
    },
}
VENDOR_STATUSES = {"approved", "pending", "blocked"}
PO_STATUSES = {"approved", "pending_approval", "closed", "cancelled"}


def template_csv(kind: str) -> str:
    template = TEMPLATES[kind]
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(template["columns"])
    writer.writerows(template["sample"])
    return buffer.getvalue()


@dataclass
class ImportResult:
    kind: str
    rows: list[dict] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)

    def error(self, row: int, column: str | None, message: str) -> None:
        self.errors.append({"row": row, "column": column, "message": message})

    def warn(self, row: int, message: str) -> None:
        self.warnings.append({"row": row, "column": None, "message": message})

    @property
    def valid(self) -> bool:
        return not self.errors and bool(self.rows)


def _read(content: bytes, kind: str, result: ImportResult) -> list[dict]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        result.error(0, None, "The file is not UTF-8 text. Please save it as CSV UTF-8.")
        return []
    reader = csv.DictReader(io.StringIO(text))
    columns = TEMPLATES[kind]["columns"]
    found = [name.strip() for name in (reader.fieldnames or [])]
    missing = [name for name in columns if name not in found]
    if missing:
        result.error(0, None, f"Missing columns: {', '.join(missing)}.")
        return []
    rows = [{(k or "").strip(): (v or "").strip() for k, v in row.items() if k} for row in reader]
    if not rows:
        result.error(0, None, "The file has no data rows.")
    if len(rows) > MAX_ROWS:
        result.error(0, None, f"The file has {len(rows)} rows. The limit is {MAX_ROWS}.")
        return []
    return rows


def _decimal(result: ImportResult, row: int, column: str, value: str, *, minimum: Decimal = Decimal("0")) -> Decimal | None:
    try:
        number = Decimal(value.replace(",", ""))
    except InvalidOperation:
        result.error(row, column, f"\"{value}\" is not a number.")
        return None
    if not number.is_finite() or number < minimum:
        result.error(row, column, f"{value} must be at least {minimum}.")
        return None
    return number


def _date(result: ImportResult, row: int, column: str, value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        result.error(row, column, f"\"{value}\" must be a date in the format YYYY-MM-DD.")
        return None


def _required(result: ImportResult, row: int, data: dict, columns: list[str]) -> bool:
    ok = True
    for column in columns:
        if not data.get(column):
            result.error(row, column, f"{column} is required.")
            ok = False
    return ok


def validate_vendors(session: Session, content: bytes) -> ImportResult:
    result = ImportResult("vendors")
    existing = list(session.scalars(select(Vendor)))
    ids = {vendor.id for vendor in existing}
    tax_ids = {normalize_identifier(vendor.tax_id): vendor.id for vendor in existing if vendor.tax_id}
    seen_ids: set[str] = set()
    seen_tax: set[str] = set()
    for number, data in enumerate(_read(content, "vendors", result), start=2):
        if not _required(result, number, data, ["vendor_id", "name", "country", "allowed_currencies", "status"]):
            continue
        vendor_id = data["vendor_id"]
        if vendor_id in ids:
            result.error(number, "vendor_id", f"{vendor_id} already exists.")
        if vendor_id in seen_ids:
            result.error(number, "vendor_id", f"{vendor_id} appears more than once in this file.")
        seen_ids.add(vendor_id)
        tax_id = normalize_identifier(data.get("tax_id"))
        if tax_id and tax_id in tax_ids:
            result.error(number, "tax_id", f"This tax ID already belongs to {tax_ids[tax_id]}.")
        if tax_id and tax_id in seen_tax:
            result.error(number, "tax_id", "This tax ID appears more than once in this file.")
        seen_tax.add(tax_id)
        if data["status"] not in VENDOR_STATUSES:
            result.error(number, "status", f"status must be one of {', '.join(sorted(VENDOR_STATUSES))}.")
        if len(data["country"]) != 2:
            result.error(number, "country", "country must be a two letter code.")
        currencies = [code.strip().upper() for code in data["allowed_currencies"].split("|") if code.strip()]
        if not currencies or any(len(code) != 3 for code in currencies):
            result.error(number, "allowed_currencies", "Use three letter codes separated by |, such as INR|USD.")
        terms = data.get("payment_terms_days") or "30"
        if not terms.isdigit():
            result.error(number, "payment_terms_days", "payment_terms_days must be a whole number.")
        result.rows.append({**data, "allowed_currencies": currencies, "payment_terms_days": int(terms) if terms.isdigit() else 30})
    return result


def validate_purchase_orders(session: Session, content: bytes) -> ImportResult:
    result = ImportResult("purchase_orders")
    existing = {po.po_number_normalized for po in session.scalars(select(PurchaseOrder))}
    vendors = {vendor.id: vendor for vendor in session.scalars(select(Vendor))}
    seen: set[str] = set()
    for number, data in enumerate(_read(content, "purchase_orders", result), start=2):
        required = ["po_number", "vendor_id", "po_date", "valid_until", "status", "currency", "approved_amount"]
        if not _required(result, number, data, required):
            continue
        key = normalize_identifier(data["po_number"])
        if key in existing:
            result.error(number, "po_number", f"{data['po_number']} already exists.")
        if key in seen:
            result.error(number, "po_number", f"{data['po_number']} appears more than once in this file.")
        seen.add(key)
        vendor = vendors.get(data["vendor_id"])
        if vendor is None:
            result.error(number, "vendor_id", f"Vendor {data['vendor_id']} does not exist.")
        elif data["currency"].upper() not in vendor.allowed_currencies:
            result.error(number, "currency", f"{vendor.name} is not permitted to bill in {data['currency']}.")
        if data["status"] not in PO_STATUSES:
            result.error(number, "status", f"status must be one of {', '.join(sorted(PO_STATUSES))}.")
        start = _date(result, number, "po_date", data["po_date"])
        end = _date(result, number, "valid_until", data["valid_until"])
        if start and end and end < start:
            result.error(number, "valid_until", "valid_until is before po_date.")
        amount = _decimal(result, number, "approved_amount", data["approved_amount"])
        tax = _decimal(result, number, "tax_rate_pct", data.get("tax_rate_pct") or "0")
        tolerance = _decimal(result, number, "tolerance_pct", data.get("tolerance_pct")
                             or str(get_settings().default_tolerance_pct))
        result.rows.append({**data, "po_date": start, "valid_until": end, "approved_amount": amount,
                            "tax_rate_pct": tax, "tolerance_pct": tolerance, "currency": data["currency"].upper()})
    return result


def validate_po_lines(session: Session, content: bytes) -> ImportResult:
    result = ImportResult("po_line_items")
    orders = {po.po_number: po for po in session.scalars(select(PurchaseOrder))}
    taken = {(line.po_id, line.line_no) for line in session.scalars(select(POLineItem))}
    seen: set[tuple[str, int]] = set()
    added: dict[str, Decimal] = {}
    for number, data in enumerate(_read(content, "po_line_items", result), start=2):
        if not _required(result, number, data, ["po_number", "line_no", "description", "quantity", "unit_price"]):
            continue
        order = orders.get(data["po_number"])
        if order is None:
            result.error(number, "po_number", f"{data['po_number']} does not exist. Import the PO first.")
            continue
        if not data["line_no"].isdigit():
            result.error(number, "line_no", "line_no must be a whole number.")
            continue
        line_no = int(data["line_no"])
        if (order.id, line_no) in taken:
            result.error(number, "line_no", f"Line {line_no} already exists on {order.po_number}.")
        if (order.po_number, line_no) in seen:
            result.error(number, "line_no", f"Line {line_no} of {order.po_number} appears more than once in this file.")
        seen.add((order.po_number, line_no))
        quantity = _decimal(result, number, "quantity", data["quantity"], minimum=Decimal("0.0001"))
        price = _decimal(result, number, "unit_price", data["unit_price"])
        if quantity is None or price is None:
            continue
        total = quantity * price
        added[order.po_number] = added.get(order.po_number, Decimal("0")) + total
        result.rows.append({**data, "po_id": order.id, "line_no": line_no, "quantity": quantity,
                            "unit_price": price, "line_total": total})
    for po_number, value in added.items():
        order = orders[po_number]
        current = sum((line.line_total for line in order.line_items), Decimal("0"))
        if current + value != order.approved_amount:
            result.warn(0, f"Lines for {po_number} will total {current + value:,.2f}, but its approved "
                           f"amount is {order.approved_amount:,.2f}.")
    return result


VALIDATORS = {
    "vendors": validate_vendors,
    "purchase_orders": validate_purchase_orders,
    "po_line_items": validate_po_lines,
}


def commit_import(session: Session, kind: str, content: bytes) -> ImportResult:
    """Validates again, because the data may have changed since the preview."""
    result = VALIDATORS[kind](session, content)
    if not result.valid:
        return result
    for row in result.rows:
        if kind == "vendors":
            session.add(Vendor(
                id=row["vendor_id"], name=row["name"], name_normalized=normalize_vendor_name(row["name"]),
                tax_id=row.get("tax_id") or None, address=row.get("address", ""), country=row["country"].upper(),
                allowed_currencies=row["allowed_currencies"], status=row["status"],
                payment_terms_days=row["payment_terms_days"], contact_email=row.get("contact_email") or None,
                is_demo=False,
            ))
        elif kind == "purchase_orders":
            session.add(PurchaseOrder(
                po_number=row["po_number"], po_number_normalized=normalize_identifier(row["po_number"]),
                vendor_id=row["vendor_id"], po_date=row["po_date"], valid_until=row["valid_until"],
                status=row["status"], currency=row["currency"], approved_amount=row["approved_amount"],
                tax_rate_pct=row["tax_rate_pct"], tolerance_pct=row["tolerance_pct"],
                department=row.get("department") or None, description=row.get("description") or None, is_demo=False,
            ))
        else:
            session.add(POLineItem(
                po_id=row["po_id"], line_no=row["line_no"], sku=row.get("sku") or None,
                description=row["description"], unit=row.get("unit") or None, quantity=row["quantity"],
                unit_price=row["unit_price"], line_total=row["line_total"],
            ))
    session.commit()
    return result
