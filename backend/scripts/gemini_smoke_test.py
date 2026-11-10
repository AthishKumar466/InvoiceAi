"""One real extraction against the live Gemini API, using one call of free quota.

Unlike the test suite, which uses a local mock, this proves that your key works and that
Google accepts the request. It reads GEMINI_API_KEY from the environment or from .env.

The call goes through the app's own usage gate, so it is counted against the daily and
per-minute limits like any other, and it is refused once the daily limit is reached.

    cd backend
    .venv/bin/python scripts/gemini_smoke_test.py
"""
from __future__ import annotations

import json
import sys
import time
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import SAMPLE_DATA_DIR, get_settings  # noqa: E402
from app.db import create_all, get_session_factory, utcnow  # noqa: E402
from app.extraction.document import open_pdf, read_text_layer  # noqa: E402
from app.extraction.gemini_client import GeminiFailure, extract_with_gemini  # noqa: E402
from app.extraction.grounding import build_evidence, evidence_score  # noqa: E402
from app.extraction.service import PROVIDER, record_gemini_outcome, reserve_gemini_call  # noqa: E402
from app.models import ApiUsage  # noqa: E402
from app.security import redact  # noqa: E402

KEY = "D01"


def calls_today() -> int:
    session = get_session_factory()()
    try:
        usage = session.get(ApiUsage, (utcnow().date(), PROVIDER))
        return usage.calls if usage else 0
    finally:
        session.close()


def main() -> int:
    settings = get_settings()
    if not settings.gemini_configured:
        print("GEMINI_API_KEY is not set. Add it to .env first. See the README.")
        return 2

    entries = json.loads((SAMPLE_DATA_DIR / "canonical" / "invoices.json").read_text())
    entry = next(item for item in entries if item["key"] == KEY)
    data = (SAMPLE_DATA_DIR / entry["file"]).read_bytes()
    document = open_pdf(data, 20)
    content = read_text_layer(document)
    document.close()

    create_all()
    print(f"Model:    {settings.gemini_model}")
    print(f"Document: {entry['file']} (synthetic)")
    print(f"Limits:   {settings.max_gemini_calls_per_day} a day, {settings.max_gemini_calls_per_minute} a minute")
    print(f"Used:     {calls_today()} today before this test")
    print("Sending one request on the Standard free tier...")
    started = time.perf_counter()
    try:
        result = extract_with_gemini(
            text=content.text, pdf_bytes=None,
            reserve_call=reserve_gemini_call, record_outcome=record_gemini_outcome,
        )
    except GeminiFailure as failure:
        print(f"FAILED ({failure.kind}): {failure}")
        cause = failure.__cause__
        if cause is not None:
            status = getattr(cause, "status_code", None) or getattr(cause, "code", None)
            print(f"Detail:   {type(cause).__name__} {status or ''} {redact(str(cause))[:600]}")
        print(f"Used:     {calls_today()} today after this test")
        return 1
    elapsed = time.perf_counter() - started
    extracted = result.data
    print(f"Response in {elapsed:.1f}s")

    expected = {
        "vendor_name": entry["vendor_name_on_document"],
        "invoice_number": entry["invoice_number"],
        "invoice_date": entry["invoice_date"],
        "po_reference": entry["po_reference"],
        "currency": entry["currency"],
        "total": Decimal(entry["total"]),
        "line_items": len(entry["line_items"]),
    }
    actual = {
        "vendor_name": extracted.vendor_name,
        "invoice_number": extracted.invoice_number,
        "invoice_date": str(extracted.invoice_date),
        "po_reference": extracted.po_reference,
        "currency": extracted.currency,
        "total": extracted.total,
        "line_items": len(extracted.line_items),
    }
    mismatches = 0
    for name, want in expected.items():
        same = actual[name] == want
        mismatches += not same
        print(f"  {'ok ' if same else 'DIFF'} {name}: {actual[name]}" + ("" if same else f" (expected {want})"))

    evidence = build_evidence(extracted, content)
    score, deductions = evidence_score(extracted, evidence, content)
    print(f"Evidence score: {score}")
    for item in deductions:
        print(f"  -{item['points']} {item['reason']}")

    print(f"Used:     {calls_today()} today after this test (attempts made: {result.attempts})")
    print("PASSED: the live API works with this key." if not mismatches else "The API works, but some fields differ.")
    return 0 if not mismatches else 1


if __name__ == "__main__":
    raise SystemExit(main())
