"""Shared fixtures. Every test gets a fresh database with the procurement data loaded.

Set TEST_DATABASE_URL to run the whole suite against PostgreSQL instead of SQLite.
"""
from __future__ import annotations

import json
import os
import time
import warnings

import pytest

warnings.filterwarnings("ignore", category=SyntaxWarning)

from app import config, db  # noqa: E402
from app.config import SAMPLE_DATA_DIR  # noqa: E402

MANIFEST = json.loads((SAMPLE_DATA_DIR / "canonical" / "invoices.json").read_text())
BY_KEY = {entry["key"]: entry for entry in MANIFEST}


def pdf_bytes(key: str) -> bytes:
    return (SAMPLE_DATA_DIR / BY_KEY[key]["file"]).read_bytes()


def pdf_name(key: str) -> str:
    return BY_KEY[key]["file"].rsplit("/", 1)[-1]


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A clean application environment, with no Gemini key and an empty database."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", os.environ.get("TEST_DATABASE_URL", ""))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("APP_ACCESS_PASSWORD", "")
    monkeypatch.setenv("AUTO_SEED", "false")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    # Pinned so a developer's .env cannot change what the tests expect.
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.6-flash")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "")
    # Tests of the per-minute limit expect an immediate fallback unless they ask to queue.
    monkeypatch.setenv("GEMINI_QUEUE_WAIT_SECONDS", "0")
    monkeypatch.setenv("MAX_GEMINI_CALLS_PER_DAY", "10")
    monkeypatch.setenv("MAX_GEMINI_CALLS_PER_MINUTE", "1000")
    monkeypatch.setenv("UPLOADS_PER_MINUTE", "1000")
    config.get_settings.cache_clear()
    db.reset_engine()
    from app.security import limiter

    limiter.reset()
    from app.models import AuditEvent  # noqa: F401  (registers all tables)

    db.Base.metadata.drop_all(db.get_engine())
    db.create_all()
    yield config.get_settings()
    db.reset_engine()
    config.get_settings.cache_clear()


@pytest.fixture
def procurement(env):
    from data_generation.seed_database import load_procurement

    with db.session_scope() as session:
        load_procurement(session)
    return env


@pytest.fixture
def session(procurement):
    factory = db.get_session_factory()
    s = factory()
    yield s
    s.close()


def process(key: str, *, name: str | None = None, data: bytes | None = None, fixture=None,
            allow_ai: bool = True, force_refresh: bool = False) -> str:
    """Uploads a sample and runs the real pipeline. Returns the invoice id."""
    from app.pipeline.intake import register_document
    from app.pipeline.runner import run_processing

    s = db.get_session_factory()()
    try:
        invoice, run = register_document(s, name or pdf_name(key), data if data is not None else pdf_bytes(key))
        invoice_id, run_id = invoice.id, run.id
    finally:
        s.close()
    run_processing(invoice_id, run_id, fixture=fixture, allow_ai=allow_ai, force_refresh=force_refresh)
    return invoice_id


def invoice_of(invoice_id: str):
    from app.models import Invoice

    s = db.get_session_factory()()
    try:
        return s.get(Invoice, invoice_id)
    finally:
        s.close()


def rules_of(invoice_id: str) -> dict:
    """The latest result for each rule code, for a compact assertion."""
    from sqlalchemy import select

    from app.models import ValidationResult

    s = db.get_session_factory()()
    try:
        rows = s.scalars(select(ValidationResult).where(ValidationResult.invoice_id == invoice_id)
                         .order_by(ValidationResult.id)).all()
        return {row.rule_code: row.outcome for row in rows}
    finally:
        s.close()


def wait_for_run(client, run_id: str, seconds: float = 20) -> dict:
    deadline = time.time() + seconds
    while time.time() < deadline:
        state = client.get(f"/api/runs/{run_id}").json()
        if state["status"] in ("completed", "failed", "interrupted"):
            return state
        time.sleep(0.03)
    raise AssertionError(f"run {run_id} did not finish")
