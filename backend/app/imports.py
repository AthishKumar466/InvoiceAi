"""Procurement data import, validated in full before anything is written.

Two routes in, one set of rules:
  * a single CSV adds vendors, POs or PO lines to an existing dataset;
  * an Excel workbook with three sheets becomes a new dataset in one step.

The same validation runs for the preview and again for the commit, and each commit is
one transaction, so a bad file can never leave procurement data half changed.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from .config import get_settings
from .datasets import default_dataset, vendor_key
from .extraction.normalize import normalize_identifier, normalize_vendor_name
from .models import POLineItem, ProcurementDataset, PurchaseOrder, Vendor

MAX_ROWS = 2_000
MAX_COLUMNS = 40
KINDS = ("vendors", "purchase_orders", "po_line_items")

TEMPLATES = {
    "vendors": {
        "columns": ["vendor_id", "name", "tax_id", "address", "country", "allowed_currencies",
                    "status", "payment_terms_days", "contact_email"],
        "optional": ["status_reason"],
        "required": ["vendor_id", "name", "country", "allowed_currencies", "status"],
        "sample": [["VEN-101", "Example Supplies Pvt. Ltd.", "29DEMOA0101A1Z1", "12 Sample Road, Bengaluru",
                    "IN", "INR|USD", "approved", "30", "accounts@example.example"]],
    },
    "purchase_orders": {
        "columns": ["po_number", "vendor_id", "po_date", "valid_until", "status", "currency",
                    "approved_amount", "tax_rate_pct", "tolerance_pct", "department", "description"],
        "optional": [],
        "required": ["po_number", "vendor_id", "po_date", "valid_until", "status", "currency", "approved_amount"],
        "sample": [["PO-2026-0901", "VEN-101", "2026-11-01", "2027-03-31", "approved", "INR",
                    "57000.00", "18", "2", "Administration", "Sample purchase order"]],
    },
    "po_line_items": {
        "columns": ["po_number", "line_no", "sku", "description", "unit", "quantity", "unit_price"],
        "optional": [],
        "required": ["po_number", "line_no", "description", "quantity", "unit_price"],
        "sample": [["PO-2026-0901", "1", "BL-PAP-A4", "A4 copier paper 75 GSM, ream of 500", "ream", "200", "285.00"]],
    },
}
SHEET_TITLES = {"vendors": "Vendors", "purchase_orders": "Purchase orders", "po_line_items": "PO lines"}
# Sheet names people actually use, compared after removing case, spaces and punctuation.
SHEET_ALIASES = {
    "vendors": {"vendors", "vendor", "vendormaster", "suppliers", "supplier"},
    "purchase_orders": {"purchaseorders", "purchaseorder", "pos", "po"},
    "po_line_items": {"polines", "poline", "polineitems", "lineitems", "lines", "purchaseorderlines"},
}
COLUMN_ALIASES = {"vendor_code": "vendor_id", "supplier_id": "vendor_id", "gstin": "tax_id",
                  "po": "po_number", "po_no": "po_number", "qty": "quantity", "price": "unit_price"}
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
    sheet: str | None = None

    def error(self, row: int, column: str | None, message: str) -> None:
        self.errors.append({"sheet": self.sheet, "row": row, "column": column, "message": message})

    def warn(self, row: int, message: str) -> None:
        self.warnings.append({"sheet": self.sheet, "row": row, "column": None, "message": message})

    @property
    def valid(self) -> bool:
        return not self.errors and bool(self.rows)


# What a file's rows are checked against: what is already in the dataset, plus what
# earlier sheets of the same workbook add.

@dataclass
class VendorRef:
    code: str
    name: str
    currencies: list[str]
    key: str | None = None


@dataclass
class PoRef:
    number: str
    vendor_code: str
    approved_amount: Decimal
    lines_total: Decimal = Decimal("0")
    line_numbers: set[int] = field(default_factory=set)
    po_id: int | None = None
    new_lines: int = 0


@dataclass
class Context:
    workbook: bool = False
    vendors: dict[str, VendorRef] = field(default_factory=dict)
    tax_ids: dict[str, str] = field(default_factory=dict)
    pos: dict[str, PoRef] = field(default_factory=dict)


def load_context(session: Session, dataset: ProcurementDataset) -> Context:
    context = Context()
    vendors = list(session.scalars(select(Vendor).where(Vendor.dataset_id == dataset.id)))
    codes = {vendor.id: vendor.code for vendor in vendors}
    for vendor in vendors:
        context.vendors[vendor.code] = VendorRef(vendor.code, vendor.name, vendor.allowed_currencies, vendor.id)
        if vendor.tax_id:
            context.tax_ids[normalize_identifier(vendor.tax_id)] = vendor.code
    orders = session.scalars(
        select(PurchaseOrder).where(PurchaseOrder.dataset_id == dataset.id).options(selectinload(PurchaseOrder.line_items))
    )
    for order in orders:
        context.pos[order.po_number_normalized] = PoRef(
            order.po_number, codes.get(order.vendor_id, order.vendor_id), order.approved_amount,
            sum((line.line_total for line in order.line_items), Decimal("0")),
            {line.line_no for line in order.line_items}, order.id,
        )
    return context


# Reading files

def _header(name: object) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", str(name or "").strip().lower()).strip("_")
    return COLUMN_ALIASES.get(key, key)


def _check_columns(found: list[str], kind: str, result: ImportResult) -> bool:
    missing = [name for name in TEMPLATES[kind]["columns"] if name not in found]
    if missing:
        where = f" in the {result.sheet} sheet" if result.sheet else ""
        result.error(0, None, f"Missing columns{where}: {', '.join(missing)}.")
        return False
    return True


def read_csv(content: bytes, kind: str, result: ImportResult) -> list[tuple[int, dict]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        result.error(0, None, "The file is not UTF-8 text. Please save it as CSV UTF-8.")
        return []
    reader = csv.DictReader(io.StringIO(text))
    found = [_header(name) for name in (reader.fieldnames or [])]
    if not _check_columns(found, kind, result):
        return []
    reader.fieldnames = found
    rows = [(number, {(k or "").strip(): (v or "").strip() for k, v in row.items() if k})
            for number, row in enumerate(reader, start=2)]
    if not rows:
        result.error(0, None, "The file has no data rows.")
    if len(rows) > MAX_ROWS:
        result.error(0, None, f"The file has {len(rows)} rows. The limit is {MAX_ROWS}.")
        return []
    return rows


def _cell(value: object) -> str:
    """Spreadsheet cells arrive typed. Each becomes the text the CSV route would see."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        # Excel stores numbers as binary floats; repr gives the shortest exact text.
        return str(int(value)) if value.is_integer() else repr(value)
    return str(value).strip()


def _sheet_kind(title: str) -> str | None:
    key = re.sub(r"[^a-z0-9]", "", title.lower())
    return next((kind for kind, names in SHEET_ALIASES.items() if key in names), None)


@dataclass
class Workbook:
    sheets: dict[str, list[tuple[int, dict]]] = field(default_factory=dict)
    titles: dict[str, str] = field(default_factory=dict)
    errors: list[dict] = field(default_factory=list)


def read_workbook(content: bytes) -> Workbook:
    """Reads the three sheets. Formulas are read as their saved values."""
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException

    book = Workbook()

    def fail(message: str, sheet: str | None = None, row: int = 0) -> None:
        book.errors.append({"sheet": sheet, "row": row, "column": None, "message": message})

    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except (zipfile.BadZipFile, InvalidFileException, KeyError, ValueError, OSError, TypeError):
        fail("This file could not be read as an Excel workbook. Save it as .xlsx and try again.")
        return book
    try:
        for sheet in workbook.worksheets:
            kind = _sheet_kind(sheet.title)
            if kind is None or kind in book.sheets:
                continue
            book.titles[kind] = sheet.title
            result = ImportResult(kind, sheet=sheet.title)
            header: list[str] | None = None
            rows: list[tuple[int, dict]] = []
            for number, values in enumerate(sheet.iter_rows(max_col=MAX_COLUMNS, values_only=True), start=1):
                cells = [_cell(value) for value in values]
                if not any(cells):
                    continue
                if header is None:
                    header = [_header(value) for value in cells]
                    if not _check_columns(header, kind, result):
                        break
                    continue
                if len(rows) >= MAX_ROWS:
                    result.error(0, None, f"The {sheet.title} sheet has more than {MAX_ROWS} rows.")
                    rows = []
                    break
                rows.append((number, {name: cells[index] for index, name in enumerate(header)
                                      if name and index < len(cells)}))
            if header is None:
                result.error(0, None, f"The {sheet.title} sheet is empty.")
            book.errors.extend(result.errors)
            book.sheets[kind] = rows
    finally:
        workbook.close()
    for kind in KINDS:
        if kind not in book.titles:
            fail(f"The workbook has no {SHEET_TITLES[kind]} sheet. Download the template to see the layout.")
    return book


# Validation, shared by both routes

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


def _required(result: ImportResult, row: int, data: dict, kind: str) -> bool:
    ok = True
    for column in TEMPLATES[kind]["required"]:
        if not data.get(column):
            result.error(row, column, f"{column} is required.")
            ok = False
    return ok


def check_vendors(rows: list[tuple[int, dict]], context: Context, result: ImportResult) -> None:
    seen_tax: set[str] = set()
    added: dict[str, VendorRef] = {}
    for number, data in rows:
        if not _required(result, number, data, "vendors"):
            continue
        code = data["vendor_id"]
        if len(code) > 40:
            result.error(number, "vendor_id", "vendor_id must be 40 characters or fewer.")
        if code in context.vendors:
            result.error(number, "vendor_id", f"{code} already exists.")
        if code in added:
            result.error(number, "vendor_id", f"{code} appears more than once in this file.")
        tax_id = normalize_identifier(data.get("tax_id"))
        if tax_id and tax_id in context.tax_ids:
            result.error(number, "tax_id", f"This tax ID already belongs to {context.tax_ids[tax_id]}.")
        if tax_id and tax_id in seen_tax:
            result.error(number, "tax_id", "This tax ID appears more than once in this file.")
        seen_tax.add(tax_id)
        status = data["status"].lower()
        if status not in VENDOR_STATUSES:
            result.error(number, "status", f"status must be one of {', '.join(sorted(VENDOR_STATUSES))}.")
        if len(data["country"]) != 2:
            result.error(number, "country", "country must be a two letter code.")
        currencies = [code_.strip().upper() for code_ in data["allowed_currencies"].split("|") if code_.strip()]
        if not currencies or any(len(item) != 3 for item in currencies):
            result.error(number, "allowed_currencies", "Use three letter codes separated by |, such as INR|USD.")
        terms = data.get("payment_terms_days") or "30"
        if not terms.isdigit():
            result.error(number, "payment_terms_days", "payment_terms_days must be a whole number.")
        added[code] = VendorRef(code, data["name"], currencies)
        result.rows.append({**data, "status": status, "allowed_currencies": currencies,
                            "payment_terms_days": int(terms) if terms.isdigit() else 30})
    for code, ref in added.items():
        context.vendors.setdefault(code, ref)
    for tax_id in seen_tax:
        if tax_id:
            context.tax_ids.setdefault(tax_id, "this file")


def check_purchase_orders(rows: list[tuple[int, dict]], context: Context, result: ImportResult) -> None:
    added: dict[str, PoRef] = {}
    tolerance_default = str(get_settings().default_tolerance_pct)
    for number, data in rows:
        if not _required(result, number, data, "purchase_orders"):
            continue
        key = normalize_identifier(data["po_number"])
        if len(data["po_number"]) > 40:
            result.error(number, "po_number", "po_number must be 40 characters or fewer.")
        if key in context.pos:
            result.error(number, "po_number", f"{data['po_number']} already exists.")
        if key in added:
            result.error(number, "po_number", f"{data['po_number']} appears more than once in this file.")
        vendor = context.vendors.get(data["vendor_id"])
        if vendor is None:
            where = " in the Vendors sheet" if context.workbook else ""
            result.error(number, "vendor_id", f"Vendor {data['vendor_id']} does not exist{where}.")
        elif data["currency"].upper() not in vendor.currencies:
            result.error(number, "currency", f"{vendor.name} is not permitted to bill in {data['currency']}.")
        status = data["status"].lower()
        if status not in PO_STATUSES:
            result.error(number, "status", f"status must be one of {', '.join(sorted(PO_STATUSES))}.")
        start = _date(result, number, "po_date", data["po_date"])
        end = _date(result, number, "valid_until", data["valid_until"])
        if start and end and end < start:
            result.error(number, "valid_until", "valid_until is before po_date.")
        amount = _decimal(result, number, "approved_amount", data["approved_amount"])
        tax = _decimal(result, number, "tax_rate_pct", data.get("tax_rate_pct") or "0")
        tolerance = _decimal(result, number, "tolerance_pct", data.get("tolerance_pct") or tolerance_default)
        if amount is not None:
            added[key] = PoRef(data["po_number"], data["vendor_id"], amount)
        result.rows.append({**data, "status": status, "po_date": start, "valid_until": end, "approved_amount": amount,
                            "tax_rate_pct": tax, "tolerance_pct": tolerance, "currency": data["currency"].upper()})
    for key, ref in added.items():
        context.pos.setdefault(key, ref)


def check_po_lines(rows: list[tuple[int, dict]], context: Context, result: ImportResult) -> None:
    seen: set[tuple[str, int]] = set()
    touched: dict[str, PoRef] = {}
    for number, data in rows:
        if not _required(result, number, data, "po_line_items"):
            continue
        order = context.pos.get(normalize_identifier(data["po_number"]))
        if order is None:
            if context.workbook:
                result.error(number, "po_number", f"{data['po_number']} is not in the Purchase orders sheet.")
            else:
                result.error(number, "po_number", f"{data['po_number']} does not exist. Import the PO first.")
            continue
        if not data["line_no"].isdigit():
            result.error(number, "line_no", "line_no must be a whole number.")
            continue
        line_no = int(data["line_no"])
        if line_no in order.line_numbers:
            result.error(number, "line_no", f"Line {line_no} already exists on {order.number}.")
        if (order.number, line_no) in seen:
            result.error(number, "line_no", f"Line {line_no} of {order.number} appears more than once in this file.")
        seen.add((order.number, line_no))
        quantity = _decimal(result, number, "quantity", data["quantity"], minimum=Decimal("0.0001"))
        price = _decimal(result, number, "unit_price", data["unit_price"])
        if quantity is None or price is None:
            continue
        total = quantity * price
        order.lines_total += total
        order.new_lines += 1
        touched[order.number] = order
        result.rows.append({**data, "po_number": order.number, "po_id": order.po_id, "line_no": line_no,
                            "quantity": quantity, "unit_price": price, "line_total": total})
    for order in touched.values():
        if order.lines_total != order.approved_amount:
            result.warn(0, f"Lines for {order.number} will total {order.lines_total:,.2f}, but its approved "
                           f"amount is {order.approved_amount:,.2f}.")
    if context.workbook:
        for order in context.pos.values():
            if order.po_id is None and order.new_lines == 0:
                result.warn(0, f"{order.number} has no lines, so invoices billed against it will go to review.")


CHECKS = {"vendors": check_vendors, "purchase_orders": check_purchase_orders, "po_line_items": check_po_lines}


# The CSV route: one record type into an existing dataset

def validate_csv(session: Session, kind: str, content: bytes, dataset: ProcurementDataset | None = None) -> ImportResult:
    dataset = dataset or default_dataset(session)
    result = ImportResult(kind)
    rows = read_csv(content, kind, result)
    if rows:
        CHECKS[kind](rows, load_context(session, dataset), result)
    return result


def validate_vendors(session: Session, content: bytes, dataset: ProcurementDataset | None = None) -> ImportResult:
    return validate_csv(session, "vendors", content, dataset)


def validate_purchase_orders(session: Session, content: bytes, dataset: ProcurementDataset | None = None) -> ImportResult:
    return validate_csv(session, "purchase_orders", content, dataset)


def validate_po_lines(session: Session, content: bytes, dataset: ProcurementDataset | None = None) -> ImportResult:
    return validate_csv(session, "po_line_items", content, dataset)


VALIDATORS = {"vendors": validate_vendors, "purchase_orders": validate_purchase_orders, "po_line_items": validate_po_lines}


def _vendor(dataset: ProcurementDataset, row: dict) -> Vendor:
    return Vendor(
        id=vendor_key(dataset, row["vendor_id"]), code=row["vendor_id"], dataset_id=dataset.id,
        name=row["name"], name_normalized=normalize_vendor_name(row["name"]), tax_id=row.get("tax_id") or None,
        address=row.get("address", ""), country=row["country"].upper(), allowed_currencies=row["allowed_currencies"],
        status=row["status"], status_reason=row.get("status_reason") or None,
        payment_terms_days=row["payment_terms_days"], contact_email=row.get("contact_email") or None,
        is_demo=False,
    )


def _purchase_order(dataset: ProcurementDataset, row: dict, vendor_id: str) -> PurchaseOrder:
    return PurchaseOrder(
        dataset_id=dataset.id, po_number=row["po_number"], po_number_normalized=normalize_identifier(row["po_number"]),
        vendor_id=vendor_id, po_date=row["po_date"], valid_until=row["valid_until"], status=row["status"],
        currency=row["currency"], approved_amount=row["approved_amount"], tax_rate_pct=row["tax_rate_pct"],
        tolerance_pct=row["tolerance_pct"], department=row.get("department") or None,
        description=row.get("description") or None, is_demo=False,
    )


def _po_line(row: dict) -> POLineItem:
    return POLineItem(
        line_no=row["line_no"], sku=row.get("sku") or None, description=row["description"],
        unit=row.get("unit") or None, quantity=row["quantity"], unit_price=row["unit_price"],
        line_total=row["line_total"],
    )


def commit_import(session: Session, kind: str, content: bytes, dataset: ProcurementDataset | None = None) -> ImportResult:
    """Validates again, because the data may have changed since the preview."""
    dataset = dataset or default_dataset(session)
    result = validate_csv(session, kind, content, dataset)
    if not result.valid:
        return result
    vendor_keys = dict(session.execute(
        select(Vendor.code, Vendor.id).where(Vendor.dataset_id == dataset.id)
    ).all())
    for row in result.rows:
        if kind == "vendors":
            session.add(_vendor(dataset, row))
        elif kind == "purchase_orders":
            session.add(_purchase_order(dataset, row, vendor_keys[row["vendor_id"]]))
        else:
            line = _po_line(row)
            line.po_id = row["po_id"]
            session.add(line)
    session.commit()
    return result


# The workbook route: a whole spreadsheet becomes a new dataset

@dataclass
class WorkbookResult:
    sheets: dict[str, ImportResult]
    errors: list[dict]
    warnings: list[dict]
    titles: dict[str, str]

    @property
    def valid(self) -> bool:
        return not self.errors and all(self.sheets.get(kind) and self.sheets[kind].rows for kind in KINDS)


def validate_workbook(content: bytes) -> WorkbookResult:
    book = read_workbook(content)
    context = Context(workbook=True)
    sheets: dict[str, ImportResult] = {}
    errors = list(book.errors)
    warnings: list[dict] = []
    for kind in KINDS:
        result = ImportResult(kind, sheet=book.titles.get(kind, SHEET_TITLES[kind]))
        if kind in book.sheets:
            CHECKS[kind](book.sheets[kind], context, result)
            if not book.sheets[kind] and not any(e["sheet"] == result.sheet for e in book.errors):
                result.error(0, None, f"The {result.sheet} sheet has no data rows.")
        sheets[kind] = result
        errors.extend(result.errors)
        warnings.extend(result.warnings)
    return WorkbookResult(sheets, errors, warnings, book.titles)


def suggested_name(file_name: str | None) -> str:
    stem = re.sub(r"\.xlsx$", "", (file_name or "").rsplit("/", 1)[-1], flags=re.I)
    words = re.sub(r"[_\-]+", " ", stem).strip()
    return (words[:1].upper() + words[1:])[:120] if words else "Uploaded procurement data"


def check_name(session: Session, name: str) -> str | None:
    """Returns a problem with the proposed dataset name, or None."""
    cleaned = name.strip()
    if not cleaned:
        return "Give the dataset a name."
    if len(cleaned) > 120:
        return "The name must be 120 characters or fewer."
    taken = session.scalar(select(ProcurementDataset.id).where(func.lower(ProcurementDataset.name) == cleaned.lower()))
    if taken is not None:
        return f"A dataset called \"{cleaned}\" already exists. Choose another name."
    return None


def create_dataset(
    session: Session, content: bytes, *, name: str, description: str | None, file_name: str | None, actor: str,
) -> tuple[WorkbookResult, ProcurementDataset | None]:
    """Validates the workbook again and, only if every row passes, writes the dataset and
    all of its rows in a single transaction."""
    result = validate_workbook(content)
    problem = check_name(session, name)
    if problem:
        result.errors.insert(0, {"sheet": None, "row": 0, "column": "name", "message": problem})
    if not result.valid:
        return result, None
    dataset = ProcurementDataset(
        name=name.strip(), description=(description or "").strip()[:300] or None, source="upload",
        file_name=(file_name or "")[:255] or None, file_sha256=hashlib.sha256(content).hexdigest(), created_by=actor,
    )
    session.add(dataset)
    try:
        session.flush()
        for row in result.sheets["vendors"].rows:
            session.add(_vendor(dataset, row))
        session.flush()
        lines: dict[str, list[dict]] = {}
        for row in result.sheets["po_line_items"].rows:
            lines.setdefault(row["po_number"], []).append(row)
        for row in result.sheets["purchase_orders"].rows:
            order = _purchase_order(dataset, row, vendor_key(dataset, row["vendor_id"]))
            order.line_items = [_po_line(line) for line in sorted(lines.get(row["po_number"], []), key=lambda r: r["line_no"])]
            session.add(order)
        session.commit()
    except IntegrityError:
        session.rollback()
        result.errors.append({"sheet": None, "row": 0, "column": None,
                              "message": "The data changed while saving. Nothing was saved; please try again."})
        return result, None
    return result, dataset


# Writing workbooks: the template and a full export

HEADER_FILL = "FFE8EDF5"


def _write_sheet(book, title: str, kind: str, rows: list[list]) -> None:
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    sheet = book.create_sheet(title)
    columns = TEMPLATES[kind]["columns"] + TEMPLATES[kind]["optional"]
    sheet.append(columns)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor=HEADER_FILL)
    for row in rows:
        sheet.append(row)
    for index, column in enumerate(columns, start=1):
        width = max([len(column)] + [len(str(row[index - 1])) for row in rows if index - 1 < len(row) and row[index - 1] is not None])
        sheet.column_dimensions[get_column_letter(index)].width = min(max(width + 2, 10), 48)
        if column in ("po_date", "valid_until"):
            for (cell,) in sheet.iter_rows(min_row=2, min_col=index, max_col=index):
                cell.number_format = "yyyy-mm-dd"
    sheet.freeze_panes = "A2"


README_LINES = [
    "InvoiceAI procurement data",
    "",
    "Fill in the three sheets and upload this file in InvoiceAI. It becomes a dataset that invoices can be checked against.",
    "Nothing is saved until every row passes validation, and an invalid file changes nothing.",
    "",
    "Vendors: one row per approved, pending or blocked vendor. vendor_id is your own code for the vendor.",
    "  allowed_currencies uses three letter codes separated by |, for example INR|USD.",
    "  status is approved, pending or blocked. status_reason is optional and shown to reviewers.",
    "Purchase orders: one row per PO. vendor_id must appear on the Vendors sheet.",
    "  Dates use YYYY-MM-DD. approved_amount is before tax. tolerance_pct defaults to the app setting.",
    "PO lines: one row per PO line. po_number must appear on the Purchase orders sheet.",
    "  The lines of a PO should add up to its approved amount; you are warned if they do not.",
    "",
    "Use synthetic data only: documents are read by a free AI tier.",
]


def _new_book():
    from openpyxl import Workbook as OpenpyxlWorkbook
    from openpyxl.styles import Font

    book = OpenpyxlWorkbook()
    readme = book.active
    readme.title = "Read me"
    for line in README_LINES:
        readme.append([line])
    readme["A1"].font = Font(bold=True, size=13)
    readme.column_dimensions["A"].width = 110
    return book


def _save(book) -> bytes:
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _typed(value: str) -> object:
    """Template values as Excel would hold them: numbers as numbers, dates as dates."""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return date.fromisoformat(value)
    if re.fullmatch(r"-?\d+(\.\d+)?", value):
        return Decimal(value) if "." in value else int(value)
    return value


def template_workbook() -> bytes:
    book = _new_book()
    for kind in KINDS:
        sample = [[_typed(value) for value in row] + [""] * len(TEMPLATES[kind]["optional"])
                  for row in TEMPLATES[kind]["sample"]]
        _write_sheet(book, SHEET_TITLES[kind], kind, sample)
    return _save(book)


def write_workbook(vendors: list[list], orders: list[list], lines: list[list]) -> bytes:
    """Rows in template column order, the optional columns last."""
    book = _new_book()
    _write_sheet(book, SHEET_TITLES["vendors"], "vendors", vendors)
    _write_sheet(book, SHEET_TITLES["purchase_orders"], "purchase_orders", orders)
    _write_sheet(book, SHEET_TITLES["po_line_items"], "po_line_items", lines)
    return _save(book)


def export_workbook(session: Session, dataset: ProcurementDataset) -> bytes:
    """The dataset in the upload format, so it can be edited and uploaded as a new one."""
    vendors = list(session.scalars(select(Vendor).where(Vendor.dataset_id == dataset.id).order_by(Vendor.code)))
    codes = {vendor.id: vendor.code for vendor in vendors}
    orders = list(session.scalars(
        select(PurchaseOrder).where(PurchaseOrder.dataset_id == dataset.id)
        .options(selectinload(PurchaseOrder.line_items)).order_by(PurchaseOrder.po_number)
    ))
    return write_workbook(
        [[v.code, v.name, v.tax_id, v.address, v.country, "|".join(v.allowed_currencies), v.status,
          v.payment_terms_days, v.contact_email, v.status_reason] for v in vendors],
        [[o.po_number, codes.get(o.vendor_id, o.vendor_id), o.po_date, o.valid_until, o.status, o.currency,
          o.approved_amount, o.tax_rate_pct, o.tolerance_pct, o.department, o.description] for o in orders],
        [[o.po_number, line.line_no, line.sku, line.description, line.unit, line.quantity, line.unit_price]
         for o in orders for line in o.line_items],
    )
