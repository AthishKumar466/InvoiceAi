"""Procurement CSV import."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.imports import TEMPLATES, commit_import, template_csv, validate_po_lines, validate_purchase_orders, validate_vendors
from app.models import PurchaseOrder, Vendor

VENDOR_HEADER = ",".join(TEMPLATES["vendors"]["columns"])
PO_HEADER = ",".join(TEMPLATES["purchase_orders"]["columns"])
LINE_HEADER = ",".join(TEMPLATES["po_line_items"]["columns"])


def csv(header, *rows):
    return ("\n".join([header, *rows]) + "\n").encode()


GOOD_VENDOR = "VEN-101,Example Supplies Pvt. Ltd.,29DEMOA0101A1Z1,12 Road,IN,INR|USD,approved,30,a@b.example"
GOOD_PO = "PO-2026-0901,VEN-001,2026-11-01,2027-03-31,approved,INR,57000.00,18,2,Admin,Test"


@pytest.mark.parametrize("kind", ["vendors", "purchase_orders", "po_line_items"])
def test_templates_are_valid_csv_with_the_expected_columns(kind):
    assert template_csv(kind).splitlines()[0] == ",".join(TEMPLATES[kind]["columns"])


def test_valid_vendor_preview_changes_nothing(session):
    result = validate_vendors(session, csv(VENDOR_HEADER, GOOD_VENDOR))
    assert result.valid and len(result.rows) == 1
    assert session.scalar(select(func.count()).select_from(Vendor)) == 10


def test_valid_vendor_commit_inserts(session):
    result = commit_import(session, "vendors", csv(VENDOR_HEADER, GOOD_VENDOR))
    assert result.valid
    vendor = session.get(Vendor, "VEN-101")
    assert vendor.allowed_currencies == ["INR", "USD"] and vendor.is_demo is False
    assert vendor.name_normalized == "example supplies"


@pytest.mark.parametrize("row,column", [
    ("VEN-001,Dup,29DEMOA9999A1Z1,x,IN,INR,approved,30,", "vendor_id"),
    ("VEN-102,Dup,27DEMOA0001A1Z5,x,IN,INR,approved,30,", "tax_id"),
    ("VEN-102,Bad,,x,India,INR,approved,30,", "country"),
    ("VEN-102,Bad,,x,IN,RUPEES,approved,30,", "allowed_currencies"),
    ("VEN-102,Bad,,x,IN,INR,active,30,", "status"),
    ("VEN-102,Bad,,x,IN,INR,approved,soon,", "payment_terms_days"),
    (",No id,,x,IN,INR,approved,30,", "vendor_id"),
])
def test_vendor_errors_name_the_row_and_column(session, row, column):
    result = validate_vendors(session, csv(VENDOR_HEADER, row))
    assert not result.valid
    assert result.errors[0]["row"] == 2 and result.errors[0]["column"] == column


def test_duplicates_inside_the_file_are_caught(session):
    result = validate_vendors(session, csv(VENDOR_HEADER, GOOD_VENDOR, GOOD_VENDOR))
    assert any("more than once" in error["message"] for error in result.errors)


def test_one_bad_row_blocks_the_whole_file(session):
    before = session.scalar(select(func.count()).select_from(Vendor))
    result = commit_import(session, "vendors", csv(VENDOR_HEADER, GOOD_VENDOR, ",,,,,,,,"))
    assert not result.valid
    assert session.scalar(select(func.count()).select_from(Vendor)) == before


def test_missing_columns_are_reported(session):
    result = validate_vendors(session, b"vendor_id,name\nVEN-1,x\n")
    assert "Missing columns" in result.errors[0]["message"]


def test_not_utf8_is_reported_not_crashed(session):
    result = validate_vendors(session, "vendor_id,name\nVEN-1,caf\xe9\n".encode("latin-1"))
    assert "UTF-8" in result.errors[0]["message"]


def test_po_import_checks_vendor_currency_and_dates(session):
    result = validate_purchase_orders(session, csv(
        PO_HEADER,
        "PO-X1,VEN-404,2026-11-01,2027-03-31,approved,INR,100,18,2,,",
        "PO-X2,VEN-001,2026-11-01,2027-03-31,approved,USD,100,18,2,,",
        "PO-X3,VEN-001,2027-11-01,2026-03-31,approved,INR,100,18,2,,",
        "PO-X4,VEN-001,01/11/2026,2027-03-31,approved,INR,100,18,2,,",
        "PO-2026-0201,VEN-001,2026-11-01,2027-03-31,approved,INR,100,18,2,,",
    ))
    messages = " ".join(error["message"] for error in result.errors)
    assert "VEN-404 does not exist" in messages
    assert "not permitted to bill in USD" in messages
    assert "before po_date" in messages
    assert "YYYY-MM-DD" in messages
    assert "PO-2026-0201 already exists" in messages


def test_po_then_lines_import_end_to_end(session):
    assert commit_import(session, "purchase_orders", csv(PO_HEADER, GOOD_PO)).valid
    result = commit_import(session, "po_line_items", csv(LINE_HEADER, "PO-2026-0901,1,BL-PAP-A4,Paper,ream,200,285.00"))
    assert result.valid and not result.warnings
    order = session.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == "PO-2026-0901"))
    session.refresh(order)
    assert order.line_items[0].line_total == 57000


def test_lines_warn_when_they_do_not_add_up_to_the_po(session):
    commit_import(session, "purchase_orders", csv(PO_HEADER, GOOD_PO))
    result = validate_po_lines(session, csv(LINE_HEADER, "PO-2026-0901,1,X,Paper,ream,100,285.00"))
    assert result.valid and "will total" in result.warnings[0]["message"]


def test_lines_for_an_unknown_po_are_refused(session):
    result = validate_po_lines(session, csv(LINE_HEADER, "PO-NOPE,1,X,Paper,ream,1,1.00"))
    assert "Import the PO first" in result.errors[0]["message"]


def test_import_over_http(procurement):
    from app.main import create_app

    with TestClient(create_app()) as client:
        template = client.get("/api/procurement/templates/vendors")
        assert template.headers["content-disposition"].endswith('invoiceai_vendors_template.csv"')
        files = {"file": ("v.csv", csv(VENDOR_HEADER, GOOD_VENDOR), "text/csv")}
        preview = client.post("/api/procurement/import/preview", data={"kind": "vendors"}, files=files).json()
        assert preview["valid"] and preview["committed"] is False
        assert client.post("/api/procurement/import/commit", data={"kind": "vendors"}, files=files).status_code == 401
        client.post("/api/auth/session", json={"name": "Asha Rao"})
        done = client.post("/api/procurement/import/commit", data={"kind": "vendors"}, files=files).json()
        assert done["committed"] is True and done["row_count"] == 1
        assert client.get("/api/vendors/VEN-101").status_code == 200
