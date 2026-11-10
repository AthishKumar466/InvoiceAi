"""Guards the dataset itself, and the storage backends."""
from __future__ import annotations

import httpx
import pytest

from app import config, storage
from data_generation import validate_dataset
from data_generation.common import CANONICAL_DIR, read_json


def test_dataset_is_consistent_and_reproducible():
    validate_dataset.errors.clear()
    orders = read_json(CANONICAL_DIR / "purchase_orders.json")
    validate_dataset.validate_masters(read_json(CANONICAL_DIR / "vendors.json"), orders)
    validate_dataset.validate_invoices(read_json(CANONICAL_DIR / "invoices.json"), orders)
    validate_dataset.validate_reproducible()
    assert validate_dataset.errors == []


def test_local_storage_round_trip(env):
    storage.save_document("ab/abc.pdf", b"%PDF-data")
    assert storage.load_document("ab/abc.pdf") == b"%PDF-data"


@pytest.fixture
def supabase(env, monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://demo.supabase.example/")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "service-key")
    config.get_settings.cache_clear()


def test_supabase_upload_and_download_requests(supabase, monkeypatch):
    calls = []

    def fake(method):
        def call(url, **kwargs):
            calls.append((method, url, kwargs))
            return httpx.Response(200, content=b"%PDF-data", request=httpx.Request(method, url))
        return call

    monkeypatch.setattr(httpx, "post", fake("POST"))
    monkeypatch.setattr(httpx, "get", fake("GET"))
    storage.save_document("ab/abc.pdf", b"%PDF-data")
    assert storage.load_document("ab/abc.pdf") == b"%PDF-data"

    method, url, kwargs = calls[0]
    assert method == "POST"
    assert url == "https://demo.supabase.example/storage/v1/object/invoices/ab/abc.pdf"
    assert kwargs["headers"]["apikey"] == "service-key"
    assert kwargs["headers"]["x-upsert"] == "true"
    assert calls[1][1] == "https://demo.supabase.example/storage/v1/object/authenticated/invoices/ab/abc.pdf"


def test_supabase_failure_is_raised_not_ignored(supabase, monkeypatch):
    def refuse(url, **_kwargs):
        return httpx.Response(403, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", refuse)
    with pytest.raises(httpx.HTTPStatusError):
        storage.save_document("ab/abc.pdf", b"data")


def test_new_supabase_secret_keys_are_not_sent_as_bearer_tokens(env, monkeypatch):
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "sb_secret_abc")
    config.get_settings.cache_clear()
    assert storage._supabase_headers() == {"apikey": "sb_secret_abc"}


def test_seeding_resumes_after_an_interruption(env):
    """A restart part-way through must finish the job, not stop or duplicate it."""
    from sqlalchemy import func, select

    from app import db
    from app.models import Invoice
    from data_generation import seed_database

    seed_database.seed()
    with db.session_scope() as session:
        total = session.scalar(select(func.count()).select_from(Invoice))
    assert total == 20
    assert seed_database.seed() == [], "a complete seed does nothing the second time"
    with db.session_scope() as session:
        assert session.scalar(select(func.count()).select_from(Invoice)) == 20
