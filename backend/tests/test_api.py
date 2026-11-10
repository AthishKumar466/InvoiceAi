"""The HTTP surface: uploads, listing, live events, security and persistence."""
from __future__ import annotations

import hashlib
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import config, db
from app.models import Invoice, ProcessingEvent, ProcessingRun
from app.pipeline import worker
from app.security import limiter
from .conftest import pdf_bytes, pdf_name, process, wait_for_run


@pytest.fixture
def client(procurement):
    from app.main import create_app

    limiter.reset()
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def signed_in(client):
    assert client.post("/api/auth/session", json={"name": "Asha Rao"}).status_code == 200
    return client


def upload(client, key="D01", name=None):
    response = client.post("/api/invoices/upload",
                           files={"file": (name or pdf_name(key), pdf_bytes(key), "application/pdf")})
    assert response.status_code == 201, response.text
    return response.json()


def test_upload_runs_the_pipeline_and_returns_a_result(client):
    created = upload(client)
    state = wait_for_run(client, created["run_id"])
    assert state["status"] == "completed"
    assert state["invoice"]["status"] == "APPROVED"
    assert [stage["status"] for stage in state["stages"]] == [
        "completed", "completed", "skipped", "completed", "completed", "completed", "completed", "completed", "completed"
    ]
    assert all(stage["finished_at"] for stage in state["stages"])


def test_stream_delivers_real_events_in_order_then_finishes(client):
    created = upload(client)
    wait_for_run(client, created["run_id"])
    with client.stream("GET", f"/api/runs/{created['run_id']}/events") as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        body = "".join(response.iter_text())
    blocks = [block for block in body.split("\n\n") if block.startswith("id:")]
    events = [json.loads(block.split("data: ", 1)[1]) for block in blocks]
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert events[0]["stage"] == "file_validation" and events[0]["status"] == "running"
    assert events[-1]["stage"] == "decision" and events[-1]["data"]["outcome"] == "APPROVED"
    assert "event: done" in body


def test_stream_resumes_after_a_reconnect(client):
    created = upload(client)
    wait_for_run(client, created["run_id"])
    with client.stream("GET", f"/api/runs/{created['run_id']}/events", headers={"Last-Event-ID": "10"}) as response:
        body = "".join(response.iter_text())
    first = json.loads([b for b in body.split("\n\n") if b.startswith("id:")][0].split("data: ", 1)[1])
    assert first["seq"] == 11


def test_a_refresh_reconstructs_the_run_from_the_database(client):
    created = upload(client)
    wait_for_run(client, created["run_id"])
    fresh = TestClient(client.app).get(f"/api/runs/{created['run_id']}").json()
    assert fresh["stages"][-1]["data"]["outcome"] == "APPROVED"
    assert fresh["stages"][3]["data"]["source"] == "local"


def test_interrupted_run_is_reported_after_a_restart(procurement):
    from app.pipeline.intake import register_document

    session = db.get_session_factory()()
    invoice, run = register_document(session, "stuck.pdf", pdf_bytes("D01"))
    invoice_id, run_id = invoice.id, run.id
    run.status, run.current_stage, invoice.status = "running", "field_extraction", "PROCESSING"
    session.commit()
    session.close()

    assert worker.recover_interrupted_runs() == 1

    session = db.get_session_factory()()
    run = session.get(ProcessingRun, run_id)
    event = session.scalars(select(ProcessingEvent).where(ProcessingEvent.run_id == run_id)
                            .order_by(ProcessingEvent.seq.desc())).first()
    assert run.status == "interrupted" and session.get(Invoice, invoice_id).status == "FAILED"
    assert event.stage == "field_extraction" and event.status == "failed"
    session.close()


def test_interrupted_invoice_can_be_retried(signed_in):
    created = upload(signed_in, "D03")
    wait_for_run(signed_in, created["run_id"])
    session = db.get_session_factory()()
    session.get(Invoice, created["invoice_id"]).status = "FAILED"
    session.commit()
    session.close()
    retry = signed_in.post(f"/api/invoices/{created['invoice_id']}/process", json={}).json()
    state = wait_for_run(signed_in, retry["run_id"])
    assert state["invoice"]["status"] == "NEEDS_REVIEW" and state["kind"] == "reprocess"


def test_reprocessing_an_approved_invoice_does_not_double_consume_the_po(signed_in):
    created = upload(signed_in)
    wait_for_run(signed_in, created["run_id"])
    before = signed_in.get("/api/purchase-orders?q=PO-2026-0201").json()["items"][0]
    retry = signed_in.post(f"/api/invoices/{created['invoice_id']}/process", json={}).json()
    state = wait_for_run(signed_in, retry["run_id"])
    after = signed_in.get("/api/purchase-orders?q=PO-2026-0201").json()["items"][0]
    assert state["invoice"]["status"] == "APPROVED"
    assert after["consumed_amount"] == before["consumed_amount"] == before["approved_amount"]


@pytest.mark.parametrize("name,data,type_,status", [
    ("notes.txt", b"hello", "text/plain", 415),
    ("fake.pdf", b"MZ not a pdf at all", "application/pdf", 415),
    ("empty.pdf", b"", "application/pdf", 422),
])
def test_bad_uploads_are_refused(client, name, data, type_, status):
    assert client.post("/api/invoices/upload", files={"file": (name, data, type_)}).status_code == status


def test_oversized_upload_is_refused(client, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    config.get_settings.cache_clear()
    data = b"%PDF-1.7\n" + b"0" * (1024 * 1024 + 10)
    response = client.post("/api/invoices/upload", files={"file": ("big.pdf", data, "application/pdf")})
    assert response.status_code == 413 and "1 MB" in response.json()["detail"]


def test_filenames_are_sanitised_and_never_used_for_storage(client):
    created = upload(client, name="../../etc/pass wd<script>.pdf")
    wait_for_run(client, created["run_id"])
    detail = client.get(f"/api/invoices/{created['invoice_id']}").json()
    assert detail["file_name"] == "pass wd_script_.pdf"
    session = db.get_session_factory()()
    assert ".." not in session.get(Invoice, created["invoice_id"]).storage_key
    session.close()


def test_exact_resubmission_can_be_detected_before_upload(client):
    digest = hashlib.sha256(pdf_bytes("D01")).hexdigest()
    assert client.post("/api/invoices/check-hash", json={"sha256": digest}).json()["exists"] is False
    created = upload(client)
    wait_for_run(client, created["run_id"])
    result = client.post("/api/invoices/check-hash", json={"sha256": digest}).json()
    assert result["exists"] is True and result["matches"][0]["invoice_number"] == "BL/2026-27/0612"


def test_inbox_search_filter_sort_and_pagination(client):
    for key in ("D01", "D03", "D04", "D05"):
        wait_for_run(client, upload(client, key)["run_id"])
    assert client.get("/api/invoices").json()["total"] == 4
    assert client.get("/api/invoices?q=Helix").json()["items"][0]["vendor_name"] == "Helix Packaging Industries"
    assert client.get("/api/invoices?q=PO-2026-0204").json()["total"] == 1
    assert client.get("/api/invoices?status=NEEDS_REVIEW").json()["total"] == 2
    assert client.get("/api/invoices?status=APPROVED,NEEDS_REVIEW").json()["total"] == 4
    assert client.get("/api/invoices?source=seed").json()["total"] == 0

    page = client.get("/api/invoices?page=2&page_size=3").json()
    assert page["total"] == 4 and len(page["items"]) == 1

    ascending = client.get("/api/invoices?sort=total_amount&direction=asc").json()["items"]
    amounts = [float(item["total_amount"]) for item in ascending]
    assert amounts == sorted(amounts)


def test_money_leaves_the_api_as_exact_strings(client):
    created = upload(client)
    wait_for_run(client, created["run_id"])
    detail = client.get(f"/api/invoices/{created['invoice_id']}").json()
    assert detail["total_amount"] == "161070.00" and detail["tax_amount"] == "24570.00"
    assert detail["line_items"][0]["unit_price"] == "285.00"


def test_detail_shows_the_po_comparison_and_highlights(client):
    created = upload(client, "D04")
    wait_for_run(client, created["run_id"])
    detail = client.get(f"/api/invoices/{created['invoice_id']}").json()
    comparison = detail["po_comparison"]
    laptop = comparison["lines"][0]
    assert laptop["price_variance_pct"] == "6.50" and laptop["price_over_tolerance"] is True
    assert laptop["po_line"]["unit_price"] == "68500.00"
    assert comparison["unbilled_po_lines"][0]["sku"] == "NG-SUP-3Y"
    box = detail["evidence"]["fields"]["invoice_number"]["bbox"]
    assert len(box) == 4 and all(0 <= value <= 1 for value in box)


def test_page_images_and_original_file_are_served(client):
    created = upload(client)
    wait_for_run(client, created["run_id"])
    page = client.get(f"/api/invoices/{created['invoice_id']}/pages/1?dpi=96")
    assert page.status_code == 200 and page.content[:4] == b"\x89PNG"
    assert client.get(f"/api/invoices/{created['invoice_id']}/pages/9").status_code == 404
    assert client.get(f"/api/invoices/{created['invoice_id']}/file").content == pdf_bytes("D01")


def test_review_endpoints_require_a_named_reviewer(client):
    created = upload(client, "D04")
    wait_for_run(client, created["run_id"])
    response = client.post(f"/api/invoices/{created['invoice_id']}/review", json={"action": "reject", "comment": "No"})
    assert response.status_code == 401


def test_review_flow_over_http(signed_in):
    created = upload(signed_in, "D06")
    wait_for_run(signed_in, created["run_id"])
    invoice_id = created["invoice_id"]

    run = signed_in.post(f"/api/invoices/{invoice_id}/corrections",
                         json={"fields": {"invoice_number": "EFM/BLR/1056"}, "comment": "From vendor copy"}).json()
    state = wait_for_run(signed_in, run["run_id"])
    assert state["kind"] == "revalidation"
    assert state["stages"][0]["status"] == "not_rerun" and state["stages"][-1]["status"] == "completed"

    detail = signed_in.get(f"/api/invoices/{invoice_id}").json()
    assert detail["status"] == "NEEDS_REVIEW" and detail["review_state"] == "ready_for_approval"

    response = signed_in.post(f"/api/invoices/{invoice_id}/review", json={"action": "approve", "comment": "Confirmed"})
    assert response.status_code == 200
    detail = signed_in.get(f"/api/invoices/{invoice_id}").json()
    assert detail["status"] == "APPROVED" and detail["decision"]["decided_by"] == "Asha Rao"
    assert len(detail["decision_history"]) == 3
    assert [item["action"] for item in detail["reviews"]] == ["approve", "correction"]

    events = signed_in.get(f"/api/invoices/{invoice_id}/audit").json()["events"]
    assert events[-1]["actor"] == "Asha Rao"


def test_shared_password_protects_the_api_but_not_health(procurement, monkeypatch):
    monkeypatch.setenv("APP_ACCESS_PASSWORD", "demo-password")
    monkeypatch.setenv("SESSION_SECRET", "test-secret")
    config.get_settings.cache_clear()
    from app.main import create_app

    limiter.reset()
    with TestClient(create_app()) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/invoices").status_code == 401
        assert client.get("/api/auth/session").json()["access_required"] is True
        assert client.post("/api/auth/session", json={"name": "A", "password": "wrong"}).status_code == 401
        assert client.post("/api/auth/session", json={"name": "A", "password": "demo-password"}).status_code == 200
        assert client.get("/api/invoices").status_code == 200


def test_tampered_session_cookie_is_refused(procurement, monkeypatch):
    monkeypatch.setenv("APP_ACCESS_PASSWORD", "demo-password")
    monkeypatch.setenv("SESSION_SECRET", "test-secret")
    config.get_settings.cache_clear()
    from app.main import create_app
    from app.security import COOKIE_NAME

    limiter.reset()
    with TestClient(create_app()) as client:
        client.post("/api/auth/session", json={"name": "A", "password": "demo-password"})
        token = client.cookies[COOKIE_NAME]
        client.cookies.clear()
        client.cookies.set(COOKIE_NAME, token[:-2] + "zz")
        assert client.get("/api/invoices").status_code == 401


def test_upload_rate_limit(client, monkeypatch):
    monkeypatch.setenv("UPLOADS_PER_MINUTE", "2")
    config.get_settings.cache_clear()
    limiter.reset()
    statuses = [client.post("/api/invoices/upload", files={"file": ("a.txt", b"x", "text/plain")}).status_code
                for _ in range(3)]
    assert statuses == [415, 415, 429]


def test_settings_never_reveal_secrets(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key-value")
    monkeypatch.setenv("APP_ACCESS_PASSWORD", "shared-password-value")
    monkeypatch.setenv("SESSION_SECRET", "signing-secret-value")
    config.get_settings.cache_clear()
    client.post("/api/auth/session", json={"name": "A", "password": "shared-password-value"})
    body = client.get("/api/settings/status").text
    assert "fake-gemini-key-value" not in body and "shared-password-value" not in body and "signing-secret-value" not in body
    assert json.loads(body)["ai"]["key_configured"] is True


def test_errors_do_not_leak_internals(client, monkeypatch):
    from app.api import invoices

    def explode(*_args, **_kwargs):
        raise RuntimeError("secret internal path /etc/app/config")

    monkeypatch.setattr(invoices, "register_document", explode)
    safe = TestClient(client.app, raise_server_exceptions=False)
    response = safe.post("/api/invoices/upload", files={"file": ("a.pdf", pdf_bytes("D01"), "application/pdf")})
    assert response.status_code == 500
    assert "secret internal" not in response.text


def test_security_headers_are_set(client):
    headers = client.get("/api/health").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in headers["content-security-policy"]


def test_analytics_are_computed_from_real_rows_and_split_by_source(client):
    wait_for_run(client, upload(client, "D01")["run_id"])
    wait_for_run(client, upload(client, "D03")["run_id"])
    process("D04")  # counts as an upload too
    session = db.get_session_factory()()
    seeded = session.scalar(select(Invoice).where(Invoice.invoice_number == "NG-INV-20688"))
    seeded.source = "seed"
    session.commit()
    session.close()

    everything = client.get("/api/analytics/overview").json()
    assert everything["totals"]["invoices"] == 3
    assert everything["totals"]["approved"] == 1 and everything["totals"]["needs_review"] == 2
    assert everything["counts"] == {"seed": 1, "live": 2}
    assert everything["value_by_currency"][0]["currency"] == "INR"
    live = client.get("/api/analytics/overview?scope=live").json()
    assert live["totals"]["invoices"] == 2
    seed = client.get("/api/analytics/overview?scope=seed").json()
    assert seed["totals"]["invoices"] == 1
    details = client.get("/api/analytics/details").json()
    assert details["rates"]["approval"] == 33.3
    assert details["extraction_sources"] == [{"source": "local", "count": 3}]


def test_exceptions_centre_lists_and_resolves(signed_in):
    created = upload(signed_in, "D03")
    wait_for_run(signed_in, created["run_id"])
    listing = signed_in.get("/api/exceptions").json()
    assert listing["total"] >= 1
    types = {item["type"]: item["open"] for item in listing["types"]}
    assert types["partial_match"] == 1
    item = next(row for row in listing["items"] if row["exception_type"] == "partial_match")
    resolved = signed_in.post(f"/api/exceptions/{item['id']}/resolve", json={"note": "Buyer confirmed"}).json()
    assert resolved["status"] == "resolved" and resolved["resolved_by"] == "Asha Rao"


def test_audit_endpoint_filters_and_verifies(client):
    wait_for_run(client, upload(client)["run_id"])
    listing = client.get("/api/audit?event_type=decision").json()
    assert listing["total"] == 1 and listing["items"][0]["invoice_label"] == "BL/2026-27/0612"
    assert client.get("/api/audit/verify").json()["valid"] is True


def test_procurement_views(client):
    vendors = client.get("/api/vendors").json()["items"]
    assert len(vendors) == 10 and {v["status"] for v in vendors} == {"approved", "pending", "blocked"}
    orders = client.get("/api/purchase-orders").json()
    assert orders["total"] == 20
    detail = client.get(f"/api/purchase-orders/{orders['items'][0]['id']}").json()
    assert detail["line_items"] and "remaining_quantity" in detail["line_items"][0]
    assert client.get("/api/vendors/VEN-404").status_code == 404


def test_settings_are_behind_the_shared_password(procurement, monkeypatch):
    monkeypatch.setenv("APP_ACCESS_PASSWORD", "demo-password")
    monkeypatch.setenv("SESSION_SECRET", "test-secret")
    config.get_settings.cache_clear()
    from app.main import create_app

    limiter.reset()
    with TestClient(create_app()) as client:
        assert client.get("/api/settings/status").status_code == 401
        client.post("/api/auth/session", json={"name": "A", "password": "demo-password"})
        assert client.get("/api/settings/status").status_code == 200
