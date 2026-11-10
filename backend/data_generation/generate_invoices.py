"""Generates the digital invoice PDFs and the manifest of expected outcomes.

Invoices are built from the canonical POs rather than authored separately, so
quantities, prices and tax always reconcile unless a scenario deliberately breaks
them. Run generate_vendors and generate_purchase_orders first.
"""
from __future__ import annotations

import shutil
from datetime import date, timedelta
from decimal import Decimal

from .common import CANONICAL_DIR, DEMO_PDF_DIR, SEED_PDF_DIR, money, read_json, write_json
from .layouts import Line, Spec, render_pdf

D = Decimal
INDIAN_TAX_STYLE = {
    "VEN-001": "igst", "VEN-002": "gst", "VEN-003": "igst", "VEN-005": "cgst_sgst",
    "VEN-006": "igst", "VEN-007": "gst", "VEN-009": "gst", "VEN-010": "cgst_sgst",
}
# Evergreen uses the same design as Brightline but different words for everything.
LABELS = {
    "VEN-005": {"number": "Tax Invoice No", "date": "Dated", "due": "Payment Due By",
                "po": "Order Ref", "title": "INVOICE"},
}


class Builder:
    def __init__(self):
        self.vendors = {v["id"]: v for v in read_json(CANONICAL_DIR / "vendors.json")}
        self.orders = {o["po_number"]: o for o in read_json(CANONICAL_DIR / "purchase_orders.json")}

    def lines(self, po_number: str, picks: dict[str, int] | None = None,
              prices: dict[str, str] | None = None) -> list[Line]:
        """Invoice lines from a PO. picks selects SKUs and quantities; None bills it all."""
        result = []
        for item in self.orders[po_number]["line_items"]:
            if picks is not None and item["sku"] not in picks:
                continue
            quantity = D(str(picks[item["sku"]])) if picks is not None else D(item["quantity"])
            price = D((prices or {}).get(item["sku"], item["unit_price"]))
            result.append(Line(item["sku"], item["description"], item["unit"], quantity, price))
        return result

    def spec(self, key, group, filename, title, po, number, invoice_date, outcome, reason, *,
             vendor_id=None, lines=None, due=True, **overrides) -> Spec:
        order = self.orders[po] if po else None
        vendor = self.vendors[vendor_id or order["vendor_id"]]
        rate = D(order["tax_rate_pct"]) if order else D("18")
        style = INDIAN_TAX_STYLE.get(vendor["id"], "none")
        if vendor["id"] == "VEN-008":
            style = "vat_rc"
        layout = vendor["layout"]
        inclusive = layout == "inclusive"
        built = lines if lines is not None else self.lines(po)
        if inclusive:
            for line in built:
                line.unit_price = money(line.unit_price * (1 + rate / 100))
        params = dict(
            key=key, group=group, filename=filename, title=title, vendor=vendor, number=number,
            invoice_date=invoice_date,
            due_date=invoice_date + timedelta(days=vendor["payment_terms_days"]) if due else None,
            po_ref=po, currency=order["currency"] if order else vendor["allowed_currencies"][0],
            lines=built, tax_rate=rate, tax_style=style, layout=layout,
            expected_outcome=outcome, expected_reason=reason,
            labels=LABELS.get(vendor["id"], {}), inclusive=inclusive,
        )
        params.update(overrides)
        return Spec(**params)


def build_specs() -> list[Spec]:
    b = Builder()
    A, R, X = "APPROVED", "NEEDS_REVIEW", "REJECTED"
    brightline_lookalike = dict(
        b.vendors["VEN-001"],
        name="Brightline Office Supply Pvt. Ltd.",
        tax_id="27DEMOX9931X1Z2",
        contact_email="billing@brightline-supply.example",
    )

    # Bundled: one lump-sum line for everything left on the PO after the first
    # three months were billed in full.
    bundled_value = sum(
        (D(item["unit_price"]) * 3 for item in b.orders["PO-2026-0105"]["line_items"]), D("0")
    )
    bundled = [Line(None, "Consolidated facility services, August to October 2026, as per PO",
                    "lot", D("1"), money(bundled_value))]

    seed = [
        b.spec("S01", "seed", "brightline_may.pdf", "Partial billing of a PO",
               "PO-2026-0101", "BL/2026-27/0118", date(2026, 5, 6), A,
               "Two of four PO lines billed, all matching.",
               lines=b.lines("PO-2026-0101", {"BL-PAP-A4": 300, "BL-PEN-BLU": 40})),
        b.spec("S02", "seed", "northgate_may.pdf", "Clean hardware invoice",
               "PO-2026-0102", "NG-INV-20188", date(2026, 5, 19), A,
               "Laptops and docks billed, all matching.",
               lines=b.lines("PO-2026-0102", {"NG-LAP-14": 8, "NG-DOCK-U": 8})),
        b.spec("S03", "seed", "saffron_june.pdf", "Clean freight invoice",
               "PO-2026-0103", "SFL2627-0041", date(2026, 6, 2), A, "All lines match."),
        b.spec("S04", "seed", "cobalt_june.pdf", "US vendor in USD",
               "PO-2026-0104", "INV-100317", date(2026, 6, 10), A,
               "US layout, mm/dd/yyyy dates and USD, with a second page of terms.", terms_page=True),
        b.spec("S05", "seed", "evergreen_june.pdf", "Split PO, first half",
               "PO-2026-0105", "EFM/BLR/0931", date(2026, 7, 1), A,
               "Three of six months billed on a split PO.",
               lines=b.lines("PO-2026-0105", {"EF-HK-MTH": 3, "EF-PC-MTH": 3, "EF-SEC-MTH": 3})),
        b.spec("S06", "seed", "evergreen_consolidated.pdf", "Bundled single-line invoice",
               "PO-2026-0105", "EFM/BLR/1012", date(2026, 10, 2), A,
               "One lump-sum line that ties exactly to the PO's remaining balance.",
               lines=bundled),
        b.spec("S07", "seed", "helix_july.pdf", "Trade invoice with HSN column",
               "PO-2026-0106", "HPI-26-214", date(2026, 7, 8), A,
               "Compact layout with an HSN column and Indian number format.",
               lines=b.lines("PO-2026-0106", {"HX-CB-5PLY": 3000, "HX-SF-STR": 90, "HX-TP-CLR": 500})),
        b.spec("S08", "seed", "lumen_july.pdf", "Tax-inclusive pricing",
               "PO-2026-0107", "LUMEN-0163", date(2026, 7, 21), A,
               "Prices include GST, so net values are derived before comparing to the PO."),
        b.spec("S09", "seed", "alpenwerk_august.pdf", "European number format",
               "PO-2026-0108", "RE-2026-3312", date(2026, 8, 4), A,
               "dd.mm.yyyy dates, 1.234,56 number format, EUR, reverse charge."),
        b.spec("S10", "seed", "brightline_august.pdf", "Clean office supplies invoice",
               "PO-2026-0109", "BL/2026-27/0355", date(2026, 8, 18), A, "All lines match."),
        b.spec("S11", "seed", "brightline_august_a.pdf", "Possible duplicate",
               "PO-2026-0109", "BL/2026-27/0355-A", date(2026, 8, 18), R,
               "Same vendor, date and amount as S10 under a near-identical number. The quantities "
               "also exceed what S10 left on the PO.",
               upload_after=["S10"], days_to_submit=4),
        b.spec("S12", "seed", "saffron_june_reissued.pdf", "Reissued duplicate, different file",
               "PO-2026-0103", "SFL2627-0041", date(2026, 6, 2), X,
               "A new file with a different hash, but the same vendor, number, date and amount as S03.",
               stamp="REPRINT", upload_after=["S03"], days_to_submit=11),
        b.spec("S13", "seed", "brightline_supply_september.pdf", "Lookalike vendor",
               "PO-2026-0109", "BSP-7781", date(2026, 9, 8), R,
               "A similar name with an unknown tax ID. Never approved on name similarity.",
               vendor=brightline_lookalike,
               lines=b.lines("PO-2026-0109", {"BL-WBD-46": 2})),
        b.spec("S14", "seed", "northgate_no_po.pdf", "Implied PO",
               None, "NG-INV-20544", date(2026, 9, 15), R,
               "No PO reference, but the lines match one open PO. It is suggested, not assumed.",
               vendor_id="VEN-002", lines=b.lines("PO-2026-0110")),
        b.spec("S15", "seed", "brightline_usd.pdf", "Currency mismatch",
               "PO-2026-0101", "BL/2026-27/0471", date(2026, 9, 21), R,
               "Billed in USD against an INR PO, and USD is not permitted for this vendor.",
               currency="USD", layout="us_style", tax_style="none", tax_rate=D("0"),
               lines=b.lines("PO-2026-0101", {"BL-FLD-LEV": 150, "BL-STP-HD": 25})),
        b.spec("S16", "seed", "saffron_lapsed_po.pdf", "PO validity lapsed",
               "PO-2026-0111", "SFL2627-0127", date(2026, 10, 9), R,
               "Invoice date falls after the PO's validity ended on 30 September 2026."),
        b.spec("S17", "seed", "redwood_october.pdf", "Vendor onboarding incomplete",
               "PO-2026-0112", "RCS-118", date(2026, 10, 13), R,
               "The vendor is pending onboarding, so it cannot be auto-approved."),
        b.spec("S18", "seed", "orchid_october.pdf", "Blocked vendor",
               "PO-2026-0113", "OGT/771", date(2026, 10, 15), X,
               "Vendor is blocked by compliance and matched on tax ID, so this is a confirmed violation."),
        b.spec("S19", "seed", "helix_october_scan.pdf", "Scanned invoice in small print",
               "PO-2026-0106", "HPI-26-302", date(2026, 10, 20), R,
               "Image-only PDF. The small-print invoice number is read correctly, but at low OCR "
               "confidence, and unlike a tax ID or PO number nothing can corroborate it.",
               lines=b.lines("PO-2026-0106", {"HX-PL-EUR": 60}), scanned=True),
        b.spec("S20", "seed", "northgate_october.pdf", "Later invoice on an open PO",
               "PO-2026-0102", "NG-INV-20601", date(2026, 10, 22), A,
               "Monitors billed five months after the laptops on the same PO. Not a duplicate.",
               lines=b.lines("PO-2026-0102", {"NG-MON-27": 8}), upload_after=["S02"]),
    ]

    demo = [
        b.spec("D01", "demo", "01_happy_path_brightline.pdf", "Happy path",
               "PO-2026-0201", "BL/2026-27/0612", date(2026, 10, 28), A,
               "Every line matches the PO and every check passes."),
        b.spec("D02", "demo", "02_duplicate_renamed_copy.pdf", "Duplicate with a new filename",
               "PO-2026-0201", "BL/2026-27/0612", date(2026, 10, 28), X,
               "Byte-identical to invoice 01. The filename change does not matter.",
               copy_of="D01", upload_after=["D01"]),
        b.spec("D03", "demo", "03_partial_po_match_helix.pdf", "Partial PO match",
               "PO-2026-0202", "HPI-26-318", date(2026, 10, 27), R,
               "Two lines match the PO. A third line was never ordered.",
               lines=b.lines("PO-2026-0202", {"HX-CB-5PLY": 1000, "HX-BW-ROLL": 60})
               + [Line("HX-SLV-CUS", "Custom printed sleeves, 2 colour", "pc", D("5000"), D("6.40"))]),
        b.spec("D04", "demo", "04_over_tolerance_northgate.pdf", "Price above tolerance",
               "PO-2026-0203", "NG-INV-20688", date(2026, 10, 29), R,
               "Laptop unit price is 6.5% above the PO, against a 2% tolerance.",
               lines=b.lines("PO-2026-0203", {"NG-LAP-14": 10, "NG-DOCK-U": 10},
                             prices={"NG-LAP-14": "72952.50"})),
        b.spec("D05", "demo", "05_within_tolerance_saffron.pdf", "Price within tolerance",
               "PO-2026-0204", "SFL2627-0133", date(2026, 10, 30), A,
               "Freight rate is 1.25% above the PO, inside the 2% tolerance. Approved with a note.",
               lines=b.lines("PO-2026-0204", {"SF-FTL-BC": 6, "SF-WH-PAL": 40},
                             prices={"SF-FTL-BC": "28350.00"})),
        b.spec("D06", "demo", "06_scanned_unreadable_evergreen.pdf", "Scanned with unreadable fields",
               "PO-2026-0205", "EFM/BLR/1056", date(2026, 10, 31), R,
               "Image-only scan. The invoice number is obscured and no due date was printed.",
               due=False, scanned=True, obscure_number=True),
        b.spec("D07", "demo", "07_scanned_clean_cobalt.pdf", "Clean scan through OCR",
               "PO-2026-0206", "INV-100482", date(2026, 10, 31), A,
               "Image-only PDF with legible fields. Approved through the OCR path.", scanned=True),
        b.spec("D08", "demo", "08_split_po_part1_alpenwerk.pdf", "Split PO, first shipment",
               "PO-2026-0207", "RE-2026-4471", date(2026, 10, 12), A,
               "60 of 100 wrenches and 20 of 40 calipers billed.",
               lines=b.lines("PO-2026-0207", {"AW-TW-200": 60, "AW-DC-150": 20})),
        b.spec("D09", "demo", "09_split_po_part2_alpenwerk.pdf", "Split PO, second shipment",
               "PO-2026-0207", "RE-2026-4519", date(2026, 10, 26), A,
               "The remaining 40 wrenches and 20 calipers. Same PO, but not a duplicate.",
               lines=b.lines("PO-2026-0207", {"AW-TW-200": 40, "AW-DC-150": 20}),
               upload_after=["D08"]),
        b.spec("D10", "demo", "10_split_po_overbilled_alpenwerk.pdf", "Split PO, over-billed",
               "PO-2026-0207", "RE-2026-4560", date(2026, 11, 2), R,
               "15 more wrenches on a PO that is already fully billed.",
               lines=b.lines("PO-2026-0207", {"AW-TW-200": 15}),
               upload_after=["D08", "D09"]),
    ]
    return seed + demo


def pdf_path(spec: Spec):
    return (SEED_PDF_DIR if spec.group == "seed" else DEMO_PDF_DIR) / spec.filename


def manifest_entry(spec: Spec) -> dict:
    return {
        "key": spec.key,
        "group": spec.group,
        "file": str(pdf_path(spec).relative_to(CANONICAL_DIR.parent)),
        "title": spec.title,
        "vendor_id": spec.vendor["id"],
        "vendor_name_on_document": spec.vendor["name"],
        "invoice_number": spec.number,
        "invoice_date": spec.invoice_date.isoformat(),
        "due_date": spec.due_date.isoformat() if spec.due_date else None,
        "po_reference": spec.po_ref,
        "currency": spec.currency,
        "layout": spec.layout,
        "tax_inclusive": spec.inclusive,
        "line_items": [
            {"sku": ln.sku, "description": ln.description, "quantity": str(ln.quantity),
             "unit_price": str(ln.unit_price), "amount": str(ln.amount)}
            for ln in spec.lines
        ],
        "subtotal": str(spec.subtotal),
        "tax": str(spec.tax_total),
        "total": str(spec.total),
        "scanned": spec.scanned,
        "obscured_invoice_number": spec.obscure_number,
        "copy_of": spec.copy_of,
        "upload_after": spec.upload_after,
        "days_to_submit": spec.days_to_submit,
        "expected_outcome": spec.expected_outcome,
        "expected_reason": spec.expected_reason,
    }


def main() -> None:
    specs = build_specs()
    for directory in (SEED_PDF_DIR, DEMO_PDF_DIR):
        directory.mkdir(parents=True, exist_ok=True)
        for old in directory.glob("*.pdf"):
            old.unlink()
    by_key = {spec.key: spec for spec in specs}
    for spec in specs:
        if spec.scanned or spec.copy_of:
            continue
        pdf_path(spec).write_bytes(render_pdf(spec))
    for spec in specs:
        if spec.copy_of:
            shutil.copyfile(pdf_path(by_key[spec.copy_of]), pdf_path(spec))
    write_json(CANONICAL_DIR / "invoices.json", [manifest_entry(spec) for spec in specs])
    digital = sum(1 for spec in specs if not spec.scanned)
    print(f"invoices.json: {len(specs)} invoices ({digital} digital, "
          f"{len(specs) - digital} scanned to be rendered by generate_scanned_pdfs)")


if __name__ == "__main__":
    main()
