"""Generates 20 purchase orders from the vendor catalogue.

Each PO exists for a reason. The 01xx series supports the seeded history and the
02xx series is reserved for the live demo, so seeded invoices can never consume a
demo PO's balance.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from .common import CANONICAL_DIR, money, read_json, write_json

OPEN_UNTIL = date(2027, 3, 31)

# po number, vendor, po date, valid until, status, tax %, tolerance %, department,
# description, [(sku, quantity)]
PURCHASE_ORDERS = [
    ("PO-2026-0101", "VEN-001", date(2026, 4, 20), OPEN_UNTIL, "approved", "18", "2", "Administration",
     "Q1 stationery replenishment",
     [("BL-PAP-A4", 300), ("BL-PEN-BLU", 40), ("BL-FLD-LEV", 150), ("BL-STP-HD", 25)]),
    ("PO-2026-0102", "VEN-002", date(2026, 4, 27), OPEN_UNTIL, "approved", "18", "2", "IT",
     "Store manager laptop refresh",
     [("NG-LAP-14", 8), ("NG-DOCK-U", 8), ("NG-MON-27", 8)]),
    ("PO-2026-0103", "VEN-003", date(2026, 5, 11), OPEN_UNTIL, "approved", "18", "2", "Supply Chain",
     "Monsoon season distribution",
     [("SF-FTL-BM", 5), ("SF-WH-PAL", 120), ("SF-INS-TR", 5)]),
    ("PO-2026-0104", "VEN-004", date(2026, 5, 18), OPEN_UNTIL, "approved", "0", "2", "IT",
     "Cloud hosting, half year",
     [("CC-CMP-STD", 3), ("CC-DB-MGD", 3), ("CC-SUP-BUS", 3)]),
    ("PO-2026-0105", "VEN-005", date(2026, 5, 25), OPEN_UNTIL, "approved", "18", "2", "Facilities",
     "Head office facility services, six months",
     [("EF-HK-MTH", 6), ("EF-PC-MTH", 6), ("EF-SEC-MTH", 6)]),
    ("PO-2026-0106", "VEN-006", date(2026, 6, 15), OPEN_UNTIL, "approved", "18", "2", "Supply Chain",
     "Packaging for festive stock build",
     [("HX-CB-5PLY", 3000), ("HX-SF-STR", 90), ("HX-TP-CLR", 500), ("HX-PL-EUR", 60)]),
    ("PO-2026-0107", "VEN-007", date(2026, 6, 22), OPEN_UNTIL, "approved", "18", "5", "Marketing",
     "Festive campaign creative",
     [("LM-CMP-FES", 1), ("LM-PHO-DAY", 3)]),
    ("PO-2026-0108", "VEN-008", date(2026, 7, 6), OPEN_UNTIL, "approved", "0", "2", "Maintenance",
     "Workshop tooling, Hosur depot",
     [("AW-SS-32", 30), ("AW-MM-PRO", 12), ("AW-DC-150", 25)]),
    ("PO-2026-0109", "VEN-001", date(2026, 7, 27), OPEN_UNTIL, "approved", "18", "2", "Administration",
     "Q2 stationery and whiteboards",
     [("BL-TON-26A", 24), ("BL-NTB-200", 400), ("BL-WBD-46", 6)]),
    ("PO-2026-0110", "VEN-002", date(2026, 8, 3), OPEN_UNTIL, "approved", "18", "2", "IT",
     "Warehouse network upgrade",
     [("NG-SW-24P", 6), ("NG-INST-D", 5), ("NG-SUP-3Y", 6)]),
    ("PO-2026-0111", "VEN-003", date(2026, 7, 1), date(2026, 9, 30), "approved", "18", "2", "Supply Chain",
     "Q2 freight contract, now lapsed",
     [("SF-FTL-BC", 8), ("SF-LTL-KG", 60), ("SF-WH-PAL", 90)]),
    ("PO-2026-0112", "VEN-009", date(2026, 9, 14), OPEN_UNTIL, "approved", "5", "2", "HR",
     "Annual day catering",
     [("RW-LUN-PL", 400), ("RW-TEA-SV", 2)]),
    ("PO-2026-0113", "VEN-010", date(2026, 8, 24), OPEN_UNTIL, "cancelled", "18", "2", "Procurement",
     "Spot purchase, cancelled by compliance",
     [("OG-MIX-LOT", 2), ("OG-FRT-LOT", 2)]),
    # Reserved for the live demo.
    ("PO-2026-0201", "VEN-001", date(2026, 10, 6), OPEN_UNTIL, "approved", "18", "2", "Administration",
     "Q3 office supplies",
     [("BL-PAP-A4", 200), ("BL-TON-26A", 12), ("BL-NTB-200", 300)]),
    ("PO-2026-0202", "VEN-006", date(2026, 10, 8), OPEN_UNTIL, "approved", "18", "2", "Supply Chain",
     "Packaging for winter stock",
     [("HX-CB-5PLY", 2000), ("HX-BW-ROLL", 120), ("HX-TP-CLR", 600)]),
    ("PO-2026-0203", "VEN-002", date(2026, 10, 12), OPEN_UNTIL, "approved", "18", "2", "IT",
     "New store rollout hardware",
     [("NG-LAP-14", 20), ("NG-DOCK-U", 20), ("NG-SUP-3Y", 20)]),
    ("PO-2026-0204", "VEN-003", date(2026, 10, 14), OPEN_UNTIL, "approved", "18", "2", "Supply Chain",
     "Festive replenishment freight",
     [("SF-FTL-BC", 6), ("SF-WH-PAL", 40), ("SF-INS-TR", 6)]),
    ("PO-2026-0205", "VEN-005", date(2026, 10, 1), OPEN_UNTIL, "approved", "18", "2", "Facilities",
     "October facility services",
     [("EF-HK-MTH", 1), ("EF-PC-MTH", 1), ("EF-HVAC-M", 1)]),
    ("PO-2026-0206", "VEN-004", date(2026, 10, 5), OPEN_UNTIL, "approved", "0", "2", "IT",
     "October cloud hosting",
     [("CC-CMP-STD", 1), ("CC-STO-TB", 20), ("CC-SUP-BUS", 1)]),
    ("PO-2026-0207", "VEN-008", date(2026, 9, 28), OPEN_UNTIL, "approved", "0", "2", "Maintenance",
     "Calibration tools, delivered in two shipments",
     [("AW-TW-200", 100), ("AW-DC-150", 40)]),
]


def build_purchase_orders(vendors: list[dict]) -> list[dict]:
    by_id = {vendor["id"]: vendor for vendor in vendors}
    orders = []
    for number, vendor_id, po_date, valid, status, tax, tolerance, dept, desc, items in PURCHASE_ORDERS:
        vendor = by_id[vendor_id]
        catalogue = {item["sku"]: item for item in vendor["catalogue"]}
        lines, approved = [], Decimal("0")
        for line_no, (sku, quantity) in enumerate(items, start=1):
            item = catalogue[sku]
            price = money(item["list_price"])
            total = money(price * quantity)
            approved += total
            lines.append({
                "line_no": line_no,
                "sku": sku,
                "description": item["description"],
                "unit": item["unit"],
                "quantity": str(quantity),
                "unit_price": str(price),
                "line_total": str(total),
            })
        orders.append({
            "po_number": number,
            "vendor_id": vendor_id,
            "po_date": po_date.isoformat(),
            "valid_until": valid.isoformat(),
            "status": status,
            "currency": vendor["allowed_currencies"][0],
            "approved_amount": str(money(approved)),
            "tax_rate_pct": tax,
            "tolerance_pct": tolerance,
            "department": dept,
            "description": desc,
            "line_items": lines,
        })
    return orders


def main() -> None:
    vendors = read_json(CANONICAL_DIR / "vendors.json")
    orders = build_purchase_orders(vendors)
    write_json(CANONICAL_DIR / "purchase_orders.json", orders)
    lines = sum(len(order["line_items"]) for order in orders)
    print(f"purchase_orders.json: {len(orders)} POs, {lines} line items")


if __name__ == "__main__":
    main()
