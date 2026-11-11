"""Procurement datasets: spreadsheets as a company's data, and checks scoped to it."""
from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select

from app import db
from app.config import SAMPLE_DATA_DIR
from app.datasets import default_dataset, resolve, vendor_key
from app.imports import create_dataset, template_workbook, validate_workbook
from app.models import ExtractionCache, Invoice, ProcurementDataset, PurchaseOrder, SchemaInfo, Vendor
from .conftest import invoice_of, pdf_bytes, pdf_name, rules_of

CLIENT_WORKBOOK = SAMPLE_DATA_DIR / "procurement" / "sample_client_procurement.xlsx"


def workbook(**sheets: list[list]) -> bytes:
    """Builds an .xlsx in memory. Keys are sheet titles with underscores for spaces."""
    book = Workbook()
    book.remove(book.active)
    for title, rows in sheets.items():
        sheet = book.create_sheet(title.replace("_", " "))
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


VENDOR_COLUMNS = ["vendor_id", "name", "tax_id", "address", "country", "allowed_currencies", "status",
                  "payment_terms_days", "contact_email"]
PO_COLUMNS = ["po_number", "vendor_id", "po_date", "valid_until", "status", "currency", "approved_amount",
              "tax_rate_pct", "tolerance_pct", "department", "description"]
LINE_COLUMNS = ["po_number", "line_no", "sku", "description", "unit", "quantity", "unit_price"]
VENDOR = ["V1", "Acme Paper Co.", "29DEMOC0001C1Z1", "1 Road", "IN", "INR", "approved", 30, "a@acme.example"]
PO = ["PO-1", "V1", "2026-11-01", "2027-03-31", "approved", "INR", 1000, 18, 2, "Admin", "Paper"]
LINE = ["PO-1", 1, "P-1", "Paper ream", "ream", 10, 100]


def good_workbook() -> bytes:
    return workbook(Vendors=[VENDOR_COLUMNS, VENDOR], Purchase_orders=[PO_COLUMNS, PO], PO_lines=[LINE_COLUMNS, LINE])


def new_dataset(session, content: bytes, name: str = "Client") -> ProcurementDataset:
    result, dataset = create_dataset(session, content, name=name, description=None, file_name="c.xlsx", actor="Asha")
    assert dataset is not None, result.errors
    return dataset


def run_in(dataset_id: int, key: str) -> str:
    from app.pipeline.intake import register_document
    from app.pipeline.runner import run_processing

    s = db.get_session_factory()()
    try:
        dataset = s.get(ProcurementDataset, dataset_id)
        invoice, run = register_document(s, pdf_name(key), pdf_bytes(key), dataset=dataset)
        invoice_id, run_id = invoice.id, run.id
    finally:
        s.close()
    run_processing(invoice_id, run_id)
    return invoice_id


# Reading and validating workbooks

def test_the_template_and_the_sample_client_workbook_are_valid():
    template = validate_workbook(template_workbook())
    assert template.valid and not template.warnings
    client = validate_workbook(CLIENT_WORKBOOK.read_bytes())
    assert client.valid
    assert [len(client.sheets[kind].rows) for kind in ("vendors", "purchase_orders", "po_line_items")] == [3, 2, 6]


def test_typed_cells_are_read_exactly():
    content = workbook(
        Vendors=[VENDOR_COLUMNS, VENDOR],
        Purchase_orders=[PO_COLUMNS, ["PO-1", "V1", "2026-11-01", "2027-03-31", "approved", "INR", 1000.1, 18, 2, "", ""]],
        PO_lines=[LINE_COLUMNS, ["PO-1", 1.0, "P-1", "Paper", "ream", 3, 333.3666666666667]],
    )
    result = validate_workbook(content)
    order = result.sheets["purchase_orders"].rows[0]
    assert str(order["approved_amount"]) == "1000.1"
    line = result.sheets["po_line_items"].rows[0]
    assert line["line_no"] == 1 and str(line["unit_price"]) == "333.3666666666667"


def test_headers_are_matched_loosely_and_sheet_names_by_alias():
    content = workbook(
        Suppliers=[["Vendor ID", "Name", "Tax ID", "Address", "Country", "Allowed currencies", "Status",
                    "Payment terms days", "Contact email"], VENDOR],
        POs=[PO_COLUMNS, PO],
        Lines=[LINE_COLUMNS, LINE],
    )
    assert validate_workbook(content).valid


def test_a_missing_sheet_is_reported():
    result = validate_workbook(workbook(Vendors=[VENDOR_COLUMNS, VENDOR], Purchase_orders=[PO_COLUMNS, PO]))
    assert not result.valid
    assert any("no PO lines sheet" in error["message"] for error in result.errors)


def test_cross_sheet_references_are_checked_with_real_row_numbers():
    content = workbook(
        Vendors=[VENDOR_COLUMNS, VENDOR],
        Purchase_orders=[PO_COLUMNS, [], PO, ["PO-2", "NOBODY", "2026-11-01", "2027-03-31", "approved", "INR", 5, 0, 2, "", ""]],
        PO_lines=[LINE_COLUMNS, LINE, ["PO-9", 1, "X", "Ghost", "pc", 1, 5]],
    )
    result = validate_workbook(content)
    errors = {(error["sheet"], error["row"], error["column"]): error["message"] for error in result.errors}
    assert "Vendor NOBODY does not exist in the Vendors sheet." == errors[("Purchase orders", 4, "vendor_id")]
    assert "PO-9 is not in the Purchase orders sheet." == errors[("PO lines", 3, "po_number")]


def test_a_po_without_lines_and_lines_that_do_not_add_up_are_warnings():
    content = workbook(
        Vendors=[VENDOR_COLUMNS, VENDOR],
        Purchase_orders=[PO_COLUMNS, PO, ["PO-2", "V1", "2026-11-01", "2027-03-31", "approved", "INR", 5, 0, 2, "", ""]],
        PO_lines=[LINE_COLUMNS, ["PO-1", 1, "P-1", "Paper ream", "ream", 10, 90]],
    )
    result = validate_workbook(content)
    assert result.valid
    messages = " ".join(warning["message"] for warning in result.warnings)
    assert "Lines for PO-1 will total 900.00" in messages
    assert "PO-2 has no lines" in messages


@pytest.mark.parametrize("content", [b"not a zip", b"PK\x03\x04broken", workbook(Other=[["a"], [1]])])
def test_unreadable_or_wrong_files_are_refused_cleanly(content):
    result = validate_workbook(content)
    assert not result.valid and result.errors


# Creating datasets

def test_a_valid_workbook_becomes_a_dataset_in_one_transaction(session):
    dataset = new_dataset(session, good_workbook(), "Acme Retail")
    vendor = session.scalar(select(Vendor).where(Vendor.dataset_id == dataset.id))
    assert vendor.code == "V1" and vendor.id == vendor_key(dataset, "V1") == f"ds{dataset.id}-V1"
    order = session.scalar(select(PurchaseOrder).where(PurchaseOrder.dataset_id == dataset.id))
    assert order.vendor_id == vendor.id and len(order.line_items) == 1 and order.line_items[0].line_total == 1000


def test_an_invalid_workbook_saves_nothing(session):
    before = session.scalar(select(func.count()).select_from(ProcurementDataset))
    bad = workbook(Vendors=[VENDOR_COLUMNS, VENDOR], Purchase_orders=[PO_COLUMNS, PO],
                   PO_lines=[LINE_COLUMNS, ["PO-1", "one", "P", "Paper", "ream", 1, 1]])
    result, dataset = create_dataset(session, bad, name="Bad", description=None, file_name="b.xlsx", actor="A")
    assert dataset is None and result.errors
    assert session.scalar(select(func.count()).select_from(ProcurementDataset)) == before


def test_dataset_names_are_unique_ignoring_case(session):
    new_dataset(session, good_workbook(), "Acme")
    result, dataset = create_dataset(session, good_workbook(), name="ACME", description=None, file_name=None, actor="A")
    assert dataset is None and "already exists" in result.errors[0]["message"]


def test_two_companies_can_use_the_same_codes_and_po_numbers(session):
    first = new_dataset(session, CLIENT_WORKBOOK.read_bytes(), "First")
    second = new_dataset(session, CLIENT_WORKBOOK.read_bytes(), "Second")
    numbers = session.scalars(select(PurchaseOrder.dataset_id).where(PurchaseOrder.po_number == "PO-2026-0201")).all()
    assert sorted(numbers) == sorted([default_dataset(session).id, first.id, second.id])


def test_an_unknown_dataset_falls_back_to_the_demo(session):
    demo = default_dataset(session)
    assert resolve(session, "9999").id == demo.id
    assert resolve(session, "nonsense").id == demo.id
    assert demo.source == "demo" and demo.name == "Demo company"


# Decisions depend on whose data an invoice is checked against

def test_the_same_invoice_gets_each_companys_decision(procurement):
    s = db.get_session_factory()()
    client = new_dataset(s, CLIENT_WORKBOOK.read_bytes(), "Sample client")
    demo_id, client_id = default_dataset(s).id, client.id
    s.close()

    demo = run_in(demo_id, "D01")
    assert invoice_of(demo).status == "APPROVED"

    toner = run_in(client_id, "D01")
    assert invoice_of(toner).status == "NEEDS_REVIEW"
    assert rules_of(toner)["FIN-005"] == "review", "this company negotiated a lower toner price"
    assert invoice_of(toner).vendor_id == f"ds{client_id}-SUP-101"

    assert invoice_of(run_in(client_id, "D07")).status == "APPROVED"

    blocked = run_in(client_id, "D03")
    assert invoice_of(blocked).status == "REJECTED"
    assert rules_of(blocked)["VEN-002"] == "reject"


def test_duplicates_are_only_searched_within_the_same_company(procurement):
    s = db.get_session_factory()()
    client_id = new_dataset(s, CLIENT_WORKBOOK.read_bytes(), "Sample client").id
    demo_id = default_dataset(s).id
    s.close()
    run_in(demo_id, "D07")
    elsewhere = run_in(client_id, "D07")
    assert rules_of(elsewhere)["DUP-001"] == "pass", "another company's invoice is not a duplicate here"
    again = run_in(client_id, "D07")
    assert invoice_of(again).status == "REJECTED" and rules_of(again)["DUP-001"] == "reject"


def test_reprocessing_keeps_the_dataset_it_was_uploaded_with(procurement):
    from app.models import ProcessingRun
    from app.pipeline.runner import run_processing

    s = db.get_session_factory()()
    client_id = new_dataset(s, CLIENT_WORKBOOK.read_bytes(), "Sample client").id
    s.close()
    invoice_id = run_in(client_id, "D01")
    with db.session_scope() as s:
        run = ProcessingRun(invoice_id=invoice_id, kind="reprocess", status="queued")
        s.add(run)
        s.flush()
        run_id = run.id
    run_processing(invoice_id, run_id)
    assert invoice_of(invoice_id).dataset_id == client_id
    assert rules_of(invoice_id)["FIN-005"] == "review"


# Over HTTP

def xlsx(content: bytes, name: str = "acme_procurement.xlsx"):
    return {"file": (name, content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}


def test_dataset_lifecycle_over_http(procurement):
    from app.main import create_app

    with TestClient(create_app()) as client:
        listed = client.get("/api/datasets").json()["items"]
        assert [item["name"] for item in listed] == ["Demo company"] and listed[0]["vendors"] == 10
        assert listed[0]["deletable"] is False

        template = client.get("/api/datasets/template")
        assert template.headers["content-type"].startswith("application/vnd.openxmlformats")
        assert load_workbook(io.BytesIO(template.content)).sheetnames == ["Read me", "Vendors", "Purchase orders", "PO lines"]

        preview = client.post("/api/datasets/preview", files=xlsx(good_workbook())).json()
        assert preview["valid"] and preview["suggested_name"] == "Acme procurement"
        assert [sheet["row_count"] for sheet in preview["sheets"]] == [1, 1, 1]

        assert client.post("/api/datasets", data={"name": "Acme"}, files=xlsx(good_workbook())).status_code == 401
        client.post("/api/auth/session", json={"name": "Asha Rao"})
        created = client.post("/api/datasets", data={"name": "Acme"}, files=xlsx(good_workbook()))
        assert created.status_code == 201
        acme = created.json()["dataset"]
        assert acme["name"] == "Acme" and acme["vendors"] == 1

        again = client.post("/api/datasets", data={"name": "acme"}, files=xlsx(good_workbook()))
        assert again.status_code == 422 and "already exists" in again.json()["detail"]

        headers = {"X-Dataset-Id": str(acme["id"])}
        vendors = client.get("/api/vendors", headers=headers).json()["items"]
        assert [(v["code"], v["name"]) for v in vendors] == [("V1", "Acme Paper Co.")]
        assert len(client.get("/api/vendors").json()["items"]) == 10, "no header means the demo company"
        assert client.get("/api/purchase-orders", headers=headers).json()["total"] == 1

        exported = client.get(f"/api/datasets/{acme['id']}/export")
        assert validate_workbook(exported.content).valid

        assert client.delete(f"/api/datasets/{listed[0]['id']}").status_code == 409
        assert client.delete(f"/api/datasets/{acme['id']}").json() == {"ok": True}
        assert [item["name"] for item in client.get("/api/datasets").json()["items"]] == ["Demo company"]


def test_wrong_file_types_are_refused_with_a_clear_message(procurement):
    from app.main import create_app

    with TestClient(create_app()) as client:
        old = client.post("/api/datasets/preview", files={"file": ("data.xls", b"x", "application/vnd.ms-excel")})
        assert old.status_code == 415 and ".xlsx" in old.json()["detail"]
        broken = client.post("/api/datasets/preview", files=xlsx(b"this is not a workbook")).json()
        assert broken["valid"] is False and "could not be read" in broken["errors"][0]["message"]


def test_uploads_record_the_chosen_dataset_and_lists_are_scoped(procurement, monkeypatch):
    from app.main import create_app
    from app.pipeline import worker

    monkeypatch.setattr(worker, "submit_processing", lambda *args, **kwargs: None)
    from app.api import invoices as invoices_api

    monkeypatch.setattr(invoices_api, "submit_processing", lambda *args, **kwargs: None)
    with TestClient(create_app()) as client:
        client.post("/api/auth/session", json={"name": "Asha Rao"})
        acme = client.post("/api/datasets", data={"name": "Acme"}, files=xlsx(good_workbook())).json()["dataset"]
        files = {"file": ("D01.pdf", pdf_bytes("D01"), "application/pdf")}
        uploaded = client.post("/api/invoices/upload", data={"dataset_id": str(acme["id"])}, files=files).json()
        assert uploaded["dataset_id"] == acme["id"]
        assert invoice_of(uploaded["invoice_id"]).dataset_id == acme["id"]

        scoped = client.get("/api/invoices", headers={"X-Dataset-Id": str(acme["id"])}).json()
        assert [item["id"] for item in scoped["items"]] == [uploaded["invoice_id"]]
        assert scoped["items"][0]["dataset_name"] == "Acme"
        assert client.get("/api/invoices").json()["total"] == 0, "the demo company has no invoices yet"

        same_file = client.post("/api/invoices/check-hash", json={"sha256": invoice_of(uploaded["invoice_id"]).file_sha256})
        assert same_file.json()["exists"] is False, "the demo company has never seen this file"

        busy = client.delete(f"/api/datasets/{acme['id']}")
        assert busy.status_code == 409 and "kept for the audit trail" in busy.json()["detail"]


# An outdated database is rebuilt, keeping the cache and the usage count

def test_an_outdated_schema_is_rebuilt_but_the_cache_survives(procurement):
    with db.session_scope() as s:
        s.add(ExtractionCache(file_sha256="a" * 64, provider="gemini", model="m", payload={}))
        s.get(SchemaInfo, 1).version = 1
    assert db.schema_is_outdated()
    assert db.prepare_database() is True
    with db.session_scope() as s:
        assert s.scalar(select(func.count()).select_from(Vendor)) == 0, "rebuilt empty, ready to seed"
        assert s.scalar(select(func.count()).select_from(ExtractionCache)) == 1
        assert s.get(SchemaInfo, 1).version == db.SCHEMA_VERSION
    assert db.prepare_database() is False


def test_every_invoice_records_its_dataset(procurement):
    from .conftest import process

    invoice = invoice_of(process("D01"))
    with db.session_scope() as s:
        assert invoice.dataset_id == default_dataset(s).id
        assert s.scalar(select(func.count()).select_from(Invoice).where(Invoice.dataset_id.is_(None))) == 0
