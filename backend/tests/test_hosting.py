"""What the hosted link depends on: documents kept in the database, and a health check
that proves the database answers."""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import config, db
from app.models import StoredDocument
from .conftest import invoice_of, pdf_bytes, process


def use_database_storage(monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "database")
    config.get_settings.cache_clear()


def test_documents_can_live_in_the_database(procurement, monkeypatch):
    use_database_storage(monkeypatch)
    invoice = invoice_of(process("D01"))
    assert invoice.status == "APPROVED", "the pipeline reads the PDF back from the database"
    with db.session_scope() as s:
        stored = s.get(StoredDocument, invoice.storage_key)
        assert stored.data == pdf_bytes("D01") and stored.size == len(pdf_bytes("D01"))


def test_the_same_file_is_stored_once(procurement, monkeypatch):
    use_database_storage(monkeypatch)
    process("D01")
    process("D02")  # identical bytes under another name
    with db.session_scope() as s:
        assert s.scalar(select(func.count()).select_from(StoredDocument)) == 1


def test_previews_and_downloads_come_from_the_database(procurement, monkeypatch):
    from app.main import create_app

    use_database_storage(monkeypatch)
    invoice_id = process("D07")
    with TestClient(create_app()) as client:
        original = client.get(f"/api/invoices/{invoice_id}/file")
        assert original.status_code == 200 and original.content == pdf_bytes("D07")
        page = client.get(f"/api/invoices/{invoice_id}/pages/1?dpi=96")
        assert page.status_code == 200 and page.headers["content-type"] == "image/png"
        assert client.get("/api/settings/status").json()["storage"]["location"] == "Inside the database"


def test_a_missing_document_is_a_clean_404(procurement, monkeypatch):
    from app.main import create_app

    use_database_storage(monkeypatch)
    invoice_id = process("D01")
    with db.session_scope() as s:
        s.query(StoredDocument).delete()
    with TestClient(create_app()) as client:
        assert client.get(f"/api/invoices/{invoice_id}/file").status_code == 404


def test_the_deep_health_check_proves_the_database_answers(procurement):
    from app.main import create_app

    with TestClient(create_app()) as client:
        body = client.get("/api/health/deep").json()
        assert body["status"] == "ok" and body["database"] == "ok"


def test_health_checks_need_no_sign_in_even_with_a_password(procurement, monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("APP_ACCESS_PASSWORD", "a-test-password")
    config.get_settings.cache_clear()
    with TestClient(create_app()) as client:
        assert client.get("/api/invoices").status_code == 401
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/health/deep").status_code == 200
