"""Generates the vendor master: 10 fictional vendors with their item catalogues."""
from __future__ import annotations

from faker import Faker

from .common import CANONICAL_DIR, RANDOM_SEED, write_json

# id, name, tax id, city line, state code, country, currencies, status, reason,
# payment terms, layout, brand colour
VENDORS = [
    ("VEN-001", "Brightline Office Supplies Pvt. Ltd.", "27DEMOA0001A1Z5",
     "Andheri East, Mumbai, Maharashtra 400069", "27", "IN", ["INR"], "approved", None, 30,
     "classic", "#1F4E79"),
    ("VEN-002", "Northgate IT Solutions Pvt. Ltd.", "29DEMOA0002A1Z3",
     "Whitefield, Bengaluru, Karnataka 560066", "29", "IN", ["INR", "USD"], "approved", None, 45,
     "modern", "#0F766E"),
    ("VEN-003", "Saffron Freight & Logistics LLP", "33DEMOA0003A1Z1",
     "Ambattur, Chennai, Tamil Nadu 600058", "33", "IN", ["INR"], "approved", None, 30,
     "compact", "#7C2D12"),
    ("VEN-004", "Cobalt Cloud Services Inc.", "98-0000004",
     "Austin, TX 78701, United States", None, "US", ["USD"], "approved", None, 30,
     "us_style", "#3730A3"),
    ("VEN-005", "Evergreen Facility Management Pvt. Ltd.", "29DEMOA0005A1Z9",
     "Koramangala, Bengaluru, Karnataka 560034", "29", "IN", ["INR"], "approved", None, 15,
     "classic", "#166534"),
    ("VEN-006", "Helix Packaging Industries", "27DEMOA0006A1Z7",
     "Chakan MIDC, Pune, Maharashtra 410501", "27", "IN", ["INR"], "approved", None, 30,
     "compact", "#334155"),
    ("VEN-007", "Lumen Creative Studio LLP", "29DEMOA0007A1Z5",
     "Indiranagar, Bengaluru, Karnataka 560038", "29", "IN", ["INR"], "approved", None, 30,
     "inclusive", "#9D174D"),
    ("VEN-008", "Alpenwerk Industrial Tools GmbH", "DE000000008",
     "70173 Stuttgart, Germany", None, "DE", ["EUR"], "approved", None, 45,
     "eu_style", "#374151"),
    ("VEN-009", "Redwood Catering Services", "29DEMOA0009A1Z1",
     "Jayanagar, Bengaluru, Karnataka 560041", "29", "IN", ["INR"], "pending",
     "Onboarding incomplete: bank verification outstanding", 30, "modern", "#92400E"),
    ("VEN-010", "Orchid General Trading Co.", "27DEMOA0010A1Z8",
     "Masjid Bunder, Mumbai, Maharashtra 400009", "27", "IN", ["INR"], "blocked",
     "Blocked by compliance: failed tax registration verification", 30, "classic", "#581C87"),
]

# sku, description, unit, list price
CATALOGUE = {
    "VEN-001": [
        ("BL-PAP-A4", "A4 copier paper 75 GSM, ream of 500", "ream", "285.00"),
        ("BL-TON-26A", "Laser toner cartridge, black", "pc", "4250.00"),
        ("BL-NTB-200", "Spiral notebook, 200 pages", "pc", "95.00"),
        ("BL-PEN-BLU", "Ball pens, blue, box of 50", "box", "410.00"),
        ("BL-FLD-LEV", "Lever arch file, A4", "pc", "145.00"),
        ("BL-STP-HD", "Heavy duty stapler", "pc", "680.00"),
        ("BL-WBD-46", "Magnetic whiteboard, 4 x 6 ft", "pc", "5900.00"),
    ],
    "VEN-002": [
        ("NG-LAP-14", "Business laptop, 14 inch, 16 GB RAM", "pc", "68500.00"),
        ("NG-DOCK-U", "USB-C docking station", "pc", "7200.00"),
        ("NG-SUP-3Y", "On-site support, 3 years", "pc", "4800.00"),
        ("NG-MON-27", "27 inch QHD monitor", "pc", "21500.00"),
        ("NG-SW-24P", "24 port managed network switch", "pc", "38000.00"),
        ("NG-INST-D", "Network installation, per day", "day", "16500.00"),
    ],
    "VEN-003": [
        ("SF-FTL-BC", "Full truck load, Bengaluru to Chennai", "trip", "28000.00"),
        ("SF-FTL-BM", "Full truck load, Bengaluru to Mumbai", "trip", "61000.00"),
        ("SF-WH-PAL", "Warehouse handling, per pallet", "pallet", "350.00"),
        ("SF-LTL-KG", "Part load freight, per 100 kg", "unit", "920.00"),
        ("SF-INS-TR", "Transit insurance, per consignment", "unit", "1800.00"),
    ],
    "VEN-004": [
        ("CC-CMP-STD", "Cloud compute, standard tier, monthly", "month", "4800.00"),
        ("CC-STO-TB", "Object storage, per TB per month", "TB", "23.00"),
        ("CC-SUP-BUS", "Business support plan, monthly", "month", "650.00"),
        ("CC-DB-MGD", "Managed database cluster, monthly", "month", "1450.00"),
        ("CC-CDN-TB", "CDN egress, per TB", "TB", "42.00"),
    ],
    "VEN-005": [
        ("EF-HK-MTH", "Housekeeping services, monthly", "month", "86000.00"),
        ("EF-PC-MTH", "Pest control services, monthly", "month", "12500.00"),
        ("EF-HVAC-M", "HVAC maintenance, monthly", "month", "24000.00"),
        ("EF-SEC-MTH", "Security guard services, monthly", "month", "142000.00"),
    ],
    "VEN-006": [
        ("HX-CB-5PLY", "Corrugated box, 5 ply, 18 x 12 x 10 in", "pc", "38.50"),
        ("HX-BW-ROLL", "Bubble wrap roll, 100 m", "roll", "640.00"),
        ("HX-TP-CLR", "Packing tape, clear, 48 mm", "roll", "52.00"),
        ("HX-SF-STR", "Stretch film roll, 500 mm", "roll", "485.00"),
        ("HX-PL-EUR", "Wooden pallet, heat treated", "pc", "1150.00"),
    ],
    "VEN-007": [
        ("LM-CMP-FES", "Festive campaign creative, full set", "set", "245000.00"),
        ("LM-PHO-DAY", "Product photography, per day", "day", "48000.00"),
        ("LM-VID-30S", "Brand video, 30 second edit", "pc", "120000.00"),
    ],
    "VEN-008": [
        ("AW-TW-200", "Torque wrench, 40-200 Nm", "pc", "184.50"),
        ("AW-DC-150", "Digital caliper, 150 mm", "pc", "96.00"),
        ("AW-SS-32", "Socket set, 32 pieces", "set", "142.00"),
        ("AW-MM-PRO", "Industrial multimeter", "pc", "228.00"),
    ],
    "VEN-009": [
        ("RW-LUN-PL", "Corporate lunch, per plate", "plate", "320.00"),
        ("RW-TEA-SV", "Tea and snacks service, per day", "day", "4500.00"),
    ],
    "VEN-010": [
        ("OG-MIX-LOT", "Mixed general merchandise lot", "lot", "96000.00"),
        ("OG-FRT-LOT", "Freight charges, per lot", "lot", "7500.00"),
    ],
}


def build_vendors() -> list[dict]:
    fake = Faker("en_IN")
    fake.seed_instance(RANDOM_SEED)
    vendors = []
    for index, (vid, name, tax_id, city, state, country, currencies, status, reason,
                terms, layout, colour) in enumerate(VENDORS, start=1):
        street = f"{fake.random_int(4, 240)}, {fake.street_name()}"
        slug = name.split()[0].lower()
        vendors.append({
            "id": vid,
            "name": name,
            "tax_id": tax_id,
            "address_lines": [street, city],
            "address": f"{street}, {city}",
            "state_code": state,
            "country": country,
            "allowed_currencies": currencies,
            "status": status,
            "status_reason": reason,
            "payment_terms_days": terms,
            "contact_email": f"accounts@{slug}.example",
            "phone": f"+91 80 5550 {index:04d}" if country == "IN" else f"+1 512 555 {index:04d}",
            "layout": layout,
            "brand_colour": colour,
            "catalogue": [
                {"sku": sku, "description": desc, "unit": unit, "list_price": price}
                for sku, desc, unit, price in CATALOGUE[vid]
            ],
        })
    return vendors


def main() -> None:
    vendors = build_vendors()
    write_json(CANONICAL_DIR / "vendors.json", vendors)
    print(f"vendors.json: {len(vendors)} vendors")


if __name__ == "__main__":
    main()
