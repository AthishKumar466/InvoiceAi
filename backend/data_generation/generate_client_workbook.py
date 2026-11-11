"""Writes a second company's procurement data as an Excel workbook, ready to upload.

It shows that a decision depends on whose data an invoice is checked against. The
company buys from three of the same suppliers as the demo company, under its own
vendor codes, and the same sample invoices give different results:

  * D01 Brightline: this company's PO has a lower negotiated toner price, so the
    invoice is 9% over and goes to review (approved against the demo data).
  * D07 Cobalt Cloud: the PO is identical, so it is approved here too.
  * D03 Helix Packaging: this company has blocked the supplier, so it is rejected
    (review against the demo data, for a partial PO match).

    python -m data_generation.generate_client_workbook
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.imports import write_workbook

from .common import CANONICAL_DIR, SAMPLE_DIR, read_json

OUTPUT = SAMPLE_DIR / "procurement" / "sample_client_procurement.xlsx"

# The client's own codes for suppliers the demo company also uses.
CODES = {"VEN-001": "SUP-101", "VEN-004": "SUP-102", "VEN-006": "SUP-103"}
BLOCKED = {"VEN-006": "Supply suspended on 1 October 2026 after a quality dispute."}
# This company negotiated a lower toner price with Brightline.
PRICE_OVERRIDES = {("PO-2026-0201", "BL-TON-26A"): Decimal("3900.00")}
COPIED_POS = ("PO-2026-0201", "PO-2026-0206")


def build() -> bytes:
    vendors = {item["id"]: item for item in read_json(CANONICAL_DIR / "vendors.json")}
    orders = {item["po_number"]: item for item in read_json(CANONICAL_DIR / "purchase_orders.json")}

    vendor_rows = []
    for source_id, code in CODES.items():
        vendor = vendors[source_id]
        status = "blocked" if source_id in BLOCKED else "approved"
        vendor_rows.append([
            code, vendor["name"], vendor["tax_id"], vendor["address"], vendor["country"],
            "|".join(vendor["allowed_currencies"]), status, vendor["payment_terms_days"],
            vendor["contact_email"], BLOCKED.get(source_id),
        ])

    order_rows, line_rows = [], []
    for number in COPIED_POS:
        order = orders[number]
        total = Decimal("0")
        for line in order["line_items"]:
            price = PRICE_OVERRIDES.get((number, line["sku"]), Decimal(line["unit_price"]))
            quantity = Decimal(line["quantity"])
            total += quantity * price
            line_rows.append([number, line["line_no"], line["sku"], line["description"], line["unit"],
                              int(quantity) if quantity == quantity.to_integral() else quantity, price])
        order_rows.append([
            number, CODES[order["vendor_id"]], date.fromisoformat(order["po_date"]),
            date.fromisoformat(order["valid_until"]), order["status"], order["currency"], total,
            Decimal(order["tax_rate_pct"]), Decimal(order["tolerance_pct"]), order["department"],
            order["description"],
        ])
    return write_workbook(vendor_rows, order_rows, line_rows)


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(build())
    print(f"Wrote {OUTPUT.relative_to(SAMPLE_DIR.parent)}")


if __name__ == "__main__":
    main()
