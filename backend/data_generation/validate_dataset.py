"""Checks that the synthetic dataset is complete and internally consistent.

    python -m data_generation.validate_dataset          # consistency checks
    python -m data_generation.validate_dataset --deep   # also proves it regenerates identically
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from decimal import Decimal

import pymupdf

from .common import CANONICAL_DIR, SAMPLE_DIR, money, read_json
from .generate_invoices import build_specs
from .generate_scanned_pdfs import scan_pdf
from .layouts import render_pdf

D = Decimal
errors: list[str] = []


def check(condition: bool, message: str) -> None:
    if not condition:
        errors.append(message)


def validate_masters(vendors: list[dict], orders: list[dict]) -> None:
    check(len(vendors) == 10, f"expected 10 vendors, found {len(vendors)}")
    check(len(orders) == 20, f"expected 20 purchase orders, found {len(orders)}")
    lines = sum(len(order["line_items"]) for order in orders)
    check(50 <= lines <= 70, f"expected 50 to 70 PO lines, found {lines}")
    check(len({v["id"] for v in vendors}) == len(vendors), "vendor IDs are not unique")
    check(len({v["tax_id"] for v in vendors}) == len(vendors), "vendor tax IDs are not unique")
    check(len({o["po_number"] for o in orders}) == len(orders), "PO numbers are not unique")

    by_id = {vendor["id"]: vendor for vendor in vendors}
    for order in orders:
        number = order["po_number"]
        vendor = by_id.get(order["vendor_id"])
        check(vendor is not None, f"{number}: unknown vendor {order['vendor_id']}")
        if vendor:
            check(order["currency"] in vendor["allowed_currencies"], f"{number}: currency not permitted for vendor")
        check(order["po_date"] <= order["valid_until"], f"{number}: validity ends before the PO date")
        total = D("0")
        for line in order["line_items"]:
            expected = money(D(line["quantity"]) * D(line["unit_price"]))
            check(expected == D(line["line_total"]), f"{number} line {line['line_no']}: quantity x price is wrong")
            total += expected
        check(total == D(order["approved_amount"]), f"{number}: lines do not add up to the approved amount")


def validate_invoices(invoices: list[dict], orders: list[dict]) -> None:
    check(25 <= len(invoices) <= 30, f"expected 25 to 30 invoices, found {len(invoices)}")
    keys = {entry["key"] for entry in invoices}
    order_numbers = {order["po_number"] for order in orders}
    outcomes = {entry["expected_outcome"] for entry in invoices}
    check(outcomes == {"APPROVED", "NEEDS_REVIEW", "REJECTED"}, "every outcome should be represented")

    for entry in invoices:
        key = entry["key"]
        path = SAMPLE_DIR / entry["file"]
        check(path.exists(), f"{key}: {entry['file']} is missing")
        for dependency in entry["upload_after"]:
            check(dependency in keys, f"{key}: depends on unknown invoice {dependency}")
        if entry["po_reference"]:
            check(entry["po_reference"] in order_numbers, f"{key}: unknown PO {entry['po_reference']}")

        subtotal = sum((D(line["amount"]) for line in entry["line_items"]), D("0"))
        for line in entry["line_items"]:
            expected = money(D(line["quantity"]) * D(line["unit_price"]))
            check(expected == D(line["amount"]), f"{key}: line arithmetic is wrong")
        check(subtotal == D(entry["subtotal"]), f"{key}: lines do not add up to the subtotal")
        if entry["tax_inclusive"]:
            check(D(entry["total"]) == subtotal, f"{key}: an inclusive total should equal its lines")
        else:
            check(D(entry["total"]) == subtotal + D(entry["tax"]), f"{key}: subtotal plus tax is wrong")

        if path.exists():
            document = pymupdf.open(path)
            text = "".join(page.get_text() for page in document)
            document.close()
            if entry["scanned"]:
                check(not text.strip(), f"{key}: a scanned PDF must have no text layer")
            else:
                check(entry["invoice_number"] in text, f"{key}: the invoice number is not in the PDF")

    copies = [entry for entry in invoices if entry["copy_of"]]
    by_key = {entry["key"]: entry for entry in invoices}
    for entry in copies:
        original = by_key[entry["copy_of"]]
        same = (SAMPLE_DIR / entry["file"]).read_bytes() == (SAMPLE_DIR / original["file"]).read_bytes()
        check(same, f"{entry['key']}: should be byte-identical to {original['key']}")


def validate_reproducible() -> None:
    """Rebuilds every PDF in memory and compares it to the file on disk."""
    from .generate_invoices import pdf_path

    for spec in build_specs():
        if spec.copy_of:
            continue
        rebuilt = scan_pdf(spec) if spec.scanned else render_pdf(spec)
        stored = pdf_path(spec).read_bytes()
        same = hashlib.sha256(rebuilt).digest() == hashlib.sha256(stored).digest()
        check(same, f"{spec.key}: regenerating does not produce an identical file")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deep", action="store_true", help="also regenerate every PDF and compare it")
    args = parser.parse_args()
    vendors = read_json(CANONICAL_DIR / "vendors.json")
    orders = read_json(CANONICAL_DIR / "purchase_orders.json")
    invoices = read_json(CANONICAL_DIR / "invoices.json")
    validate_masters(vendors, orders)
    validate_invoices(invoices, orders)
    if args.deep:
        validate_reproducible()
    if errors:
        print(f"{len(errors)} problem(s) found:")
        for error in errors:
            print(f"  - {error}")
        sys.exit(1)
    lines = sum(len(order["line_items"]) for order in orders)
    print(f"Dataset is consistent: {len(vendors)} vendors, {len(orders)} POs, {lines} PO lines, {len(invoices)} invoices.")
    if args.deep:
        print("Regeneration is byte-identical.")


if __name__ == "__main__":
    main()
