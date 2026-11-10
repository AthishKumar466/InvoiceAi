"""Runs the local parser over every sample PDF and compares it with the manifest.

The manifest is the ground truth written by the generators. This is the check that
the parser really reads all six layouts, the OCR path included.
"""
from __future__ import annotations

import json
from decimal import Decimal

import pytest

from app.config import SAMPLE_DATA_DIR
from app.extraction.document import has_usable_text, open_pdf, read_text_layer
from app.extraction.local_parser import parse_invoice
from app.extraction.ocr import ocr_document
from app.extraction.normalize import normalize_identifier, normalize_vendor_name

MANIFEST = json.loads((SAMPLE_DATA_DIR / "canonical" / "invoices.json").read_text())


def read(entry):
    data = (SAMPLE_DATA_DIR / entry["file"]).read_bytes()
    document = open_pdf(data, 20)
    content = read_text_layer(document)
    if not has_usable_text(content):
        content = ocr_document(document)
    return parse_invoice(content), content


@pytest.mark.parametrize("entry", MANIFEST, ids=[entry["key"] for entry in MANIFEST])
def test_parser_matches_manifest(entry):
    extracted, content = read(entry)

    assert content.method == ("ocr" if entry["scanned"] else "text")
    assert normalize_vendor_name(extracted.vendor_name) == normalize_vendor_name(
        entry["vendor_name_on_document"]
    )
    if entry["obscured_invoice_number"]:
        assert extracted.invoice_number is None
    else:
        assert normalize_identifier(extracted.invoice_number) == normalize_identifier(entry["invoice_number"])
    assert str(extracted.invoice_date) == entry["invoice_date"]
    assert (str(extracted.due_date) if extracted.due_date else None) == entry["due_date"]
    assert extracted.po_reference == entry["po_reference"]
    assert extracted.currency == entry["currency"]
    assert extracted.total == Decimal(entry["total"])
    assert (extracted.tax_total or Decimal("0")) == Decimal(entry["tax"])

    assert len(extracted.line_items) == len(entry["line_items"])
    for line, expected in zip(extracted.line_items, entry["line_items"]):
        assert line.quantity == Decimal(expected["quantity"])
        assert line.unit_price == Decimal(expected["unit_price"])
        assert line.line_total == Decimal(expected["amount"])
        # The compact layout prints an HSN code rather than an item code.
        assert line.sku == (None if entry["layout"] == "compact" else expected["sku"])
        assert " ".join((line.description or "").split()) == expected["description"]
