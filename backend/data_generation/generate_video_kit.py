"""Writes a ready-to-upload kit for the demo video: a new company's procurement
spreadsheet and invoices that each produce a known decision against it.

None of it appears in the demo data, so in the video everything is uploaded from
scratch: first the spreadsheet, then the invoices.

    1_marigold_happy_path.pdf        APPROVED      every line matches the PO
    2_tarang_price_over_tolerance    NEEDS_REVIEW  reefer trips billed 6% above the PO, tolerance 2%
    3_sunvale_blocked_vendor         REJECTED      the company has blocked this supplier
    4_marigold_sent_again.pdf        REJECTED      byte-identical to file 1 under a new name
    5_orbit_scanned.pdf              APPROVED      image-only scan, read through OCR (slower)

    python -m data_generation.generate_video_kit
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.imports import write_workbook

from . import layouts
from .common import ROOT
from .generate_scanned_pdfs import scan_pdf
from .layouts import Line, Spec, render_pdf

OUTPUT_DIR = ROOT / "demo_video_kit"
WORKBOOK = "Kestrel Foods.xlsx"
D = Decimal

BUYER = {
    "name": "Kestrel Foods Private Limited",
    "tax_id": "27DEMOK0000K1Z9",
    "address": ["Plot 22, Hinjawadi Phase 2", "Pune, Maharashtra 411057", "India"],
    "state_code": "27",
}

VENDORS = {
    "KF-V01": {
        "name": "Marigold Packaging Pvt. Ltd.", "tax_id": "27DEMOK0101K1Z3",
        "address_lines": ["Unit 7, Bhosari MIDC", "Pune, Maharashtra 411026"],
        "state_code": "27", "terms": 30, "contact_email": "accounts@marigold-pack.example",
        "phone": "+91 20 5550 0101", "layout": "classic", "brand_colour": "#8A3B12",
        "status": "approved", "reason": None,
    },
    "KF-V02": {
        "name": "Tarang Cold Chain Logistics LLP", "tax_id": "29DEMOK0102K1Z1",
        "address_lines": ["41 Peenya Industrial Area", "Bengaluru, Karnataka 560058"],
        "state_code": "29", "terms": 15, "contact_email": "billing@tarang-coldchain.example",
        "phone": "+91 80 5550 0102", "layout": "modern", "brand_colour": "#0F6E6E",
        "status": "approved", "reason": None,
    },
    "KF-V03": {
        "name": "Sunvale Spices Trading Co.", "tax_id": "33DEMOK0103K1Z8",
        "address_lines": ["12 Mint Street", "Chennai, Tamil Nadu 600079"],
        "state_code": "33", "terms": 30, "contact_email": "sales@sunvale-spices.example",
        "phone": "+91 44 5550 0103", "layout": "compact", "brand_colour": "#7A5C00",
        "status": "blocked",
        "reason": "Supply suspended on 15 October 2026 after a failed food-safety audit.",
    },
    "KF-V04": {
        "name": "Orbit Facility Services Pvt. Ltd.", "tax_id": "27DEMOK0104K1Z6",
        "address_lines": ["3rd Floor, Baner Business Bay", "Pune, Maharashtra 411045"],
        "state_code": "27", "terms": 30, "contact_email": "invoices@orbit-fs.example",
        "phone": "+91 20 5550 0104", "layout": "classic", "brand_colour": "#3B3B98",
        "status": "approved", "reason": None,
    },
}

# po_number: (vendor, po date, department, description, tolerance %, lines)
ORDERS = {
    "PO-KF-1001": ("KF-V01", date(2026, 10, 6), "Operations", "Retail packaging for Q4", "2", [
        ("MG-BOX-12", "Corrugated shipping box, 12 x 10 x 8 in", "pc", 2000, "38.50"),
        ("MG-LBL-FR", "Food-grade product labels, roll of 1000", "roll", 40, "1250.00"),
        ("MG-TAPE-48", "Packing tape 48 mm, carton of 36", "carton", 15, "1980.00"),
    ]),
    "PO-KF-1002": ("KF-V02", date(2026, 10, 9), "Supply chain", "Refrigerated transport, October", "2", [
        ("TR-REEF-PB", "Reefer truck trip, Pune to Bengaluru", "trip", 6, "42000.00"),
        ("TR-LOAD", "Loading and unloading crew", "trip", 6, "2500.00"),
    ]),
    "PO-KF-1003": ("KF-V03", date(2026, 9, 18), "Purchasing", "Whole spices for festive range", "2", [
        ("SV-CARD-G", "Green cardamom, 8 mm bold", "kg", 120, "2450.00"),
        ("SV-PEP-BL", "Black pepper, Malabar garbled", "kg", 300, "640.00"),
    ]),
    "PO-KF-1004": ("KF-V04", date(2026, 10, 1), "Administration", "Office housekeeping, October", "2", [
        ("OF-HK-DAY", "Housekeeping, per staff per day", "day", 52, "1300.00"),
        ("OF-PEST", "Pest control visit", "visit", 12, "800.00"),
    ]),
}
TAX_RATE = D("18")


def _vendor_for_layout(code: str) -> dict:
    v = VENDORS[code]
    return {"id": code, "name": v["name"], "tax_id": v["tax_id"], "address_lines": v["address_lines"],
            "contact_email": v["contact_email"], "phone": v["phone"], "brand_colour": v["brand_colour"]}


def _spec(key: str, po: str, number: str, invoice_date: date, outcome: str, reason: str,
          prices: dict[str, str] | None = None, scanned: bool = False) -> Spec:
    vendor_code, _, _, _, _, lines = ORDERS[po]
    vendor = VENDORS[vendor_code]
    built = [Line(sku, description, unit, D(quantity), D((prices or {}).get(sku, price)))
             for sku, description, unit, quantity, price in lines]
    style = "cgst_sgst" if vendor["state_code"] == BUYER["state_code"] else "igst"
    return Spec(
        key=key, group="video", filename="", title=reason, vendor=_vendor_for_layout(vendor_code),
        number=number, invoice_date=invoice_date,
        due_date=invoice_date + timedelta(days=vendor["terms"]), po_ref=po, currency="INR",
        lines=built, tax_rate=TAX_RATE, tax_style=style, layout=vendor["layout"],
        expected_outcome=outcome, expected_reason=reason, scanned=scanned,
    )


def workbook() -> bytes:
    vendor_rows = [
        [code, v["name"], v["tax_id"], ", ".join(v["address_lines"]), "IN", "INR", v["status"],
         v["terms"], v["contact_email"], v["reason"]]
        for code, v in VENDORS.items()
    ]
    order_rows, line_rows = [], []
    for number, (vendor, po_date, department, description, tolerance, lines) in ORDERS.items():
        total = sum((D(quantity) * D(price) for _, _, _, quantity, price in lines), D("0"))
        order_rows.append([number, vendor, po_date, date(2027, 3, 31), "approved", "INR", total,
                           TAX_RATE, D(tolerance), department, description])
        for index, (sku, text, unit, quantity, price) in enumerate(lines, start=1):
            line_rows.append([number, index, sku, text, unit, quantity, D(price)])
    return write_workbook(vendor_rows, order_rows, line_rows)


def main() -> None:
    layouts.BUYER = BUYER  # The invoices are billed to the new company.
    OUTPUT_DIR.mkdir(exist_ok=True)
    (OUTPUT_DIR / WORKBOOK).write_bytes(workbook())

    happy = render_pdf(_spec("K1", "PO-KF-1001", "MPL/26-27/0457", date(2026, 11, 4), "APPROVED",
                             "Every line matches the PO."))
    files = {
        "1_marigold_happy_path.pdf": happy,
        "2_tarang_price_over_tolerance.pdf": render_pdf(_spec(
            "K2", "PO-KF-1002", "TCC/2627/0213", date(2026, 11, 3), "NEEDS_REVIEW",
            "Reefer trips billed at 44,520, 6% above the PO price of 42,000.",
            prices={"TR-REEF-PB": "44520.00"})),
        "3_sunvale_blocked_vendor.pdf": render_pdf(_spec(
            "K3", "PO-KF-1003", "SST-1189", date(2026, 11, 2), "REJECTED",
            "The supplier is blocked in the company's vendor master.")),
        # Byte-identical to file 1: the same invoice sent again under another name.
        "4_marigold_sent_again.pdf": happy,
        "5_orbit_scanned.pdf": scan_pdf(_spec(
            "K5", "PO-KF-1004", "OFS/PN/1102", date(2026, 11, 1), "APPROVED",
            "A clean scan, read through OCR.", scanned=True)),
    }
    for name, data in files.items():
        (OUTPUT_DIR / name).write_bytes(data)
    print(f"Wrote {len(files) + 1} files to {OUTPUT_DIR.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
