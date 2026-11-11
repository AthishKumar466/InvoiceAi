"""Loads the procurement master data and builds the invoice history.

History is not inserted by hand. Each seed invoice goes through the real pipeline, on
a shifted clock, so every dashboard figure comes from actual processing. Seeded
invoices are flagged source='seed' and the local parser is used, so seeding spends no
API quota.

    python -m data_generation.seed_database            # seed if empty
    python -m data_generation.seed_database --reset    # rebuild from scratch
"""
from __future__ import annotations

import argparse
import hashlib
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select

from app import audit
from app.datasets import ensure_demo_dataset
from app.db import create_all, drop_rebuildable, get_engine, get_session_factory, session_scope, shifted_clock
from app.extraction.normalize import normalize_identifier, normalize_vendor_name
from app.models import Invoice, POLineItem, PurchaseOrder, Vendor
from app.pipeline.intake import register_document
from app.pipeline.runner import run_processing

from .common import CANONICAL_DIR, SAMPLE_DIR, read_json


def load_procurement(session) -> None:
    """Loads the demo dataset. Its vendor codes double as their keys."""
    dataset = ensure_demo_dataset(session)
    for item in read_json(CANONICAL_DIR / "vendors.json"):
        session.add(Vendor(
            id=item["id"], code=item["id"], dataset_id=dataset.id,
            name=item["name"], name_normalized=normalize_vendor_name(item["name"]),
            tax_id=item["tax_id"], address=item["address"], country=item["country"],
            allowed_currencies=item["allowed_currencies"], status=item["status"],
            status_reason=item["status_reason"], payment_terms_days=item["payment_terms_days"],
            contact_email=item["contact_email"], is_demo=True,
        ))
    session.flush()
    for item in read_json(CANONICAL_DIR / "purchase_orders.json"):
        order = PurchaseOrder(
            dataset_id=dataset.id, po_number=item["po_number"], po_number_normalized=normalize_identifier(item["po_number"]),
            vendor_id=item["vendor_id"], po_date=date.fromisoformat(item["po_date"]),
            valid_until=date.fromisoformat(item["valid_until"]), status=item["status"],
            currency=item["currency"], approved_amount=Decimal(item["approved_amount"]),
            tax_rate_pct=Decimal(item["tax_rate_pct"]), tolerance_pct=Decimal(item["tolerance_pct"]),
            department=item["department"], description=item["description"], is_demo=True,
        )
        order.line_items = [
            POLineItem(line_no=line["line_no"], sku=line["sku"], description=line["description"],
                       unit=line["unit"], quantity=Decimal(line["quantity"]),
                       unit_price=Decimal(line["unit_price"]), line_total=Decimal(line["line_total"]))
            for line in item["line_items"]
        ]
        session.add(order)


def _submitted_at(entry: dict) -> datetime:
    day = date.fromisoformat(entry["invoice_date"]) + timedelta(days=entry["days_to_submit"])
    # Spread across the working day, in a way that stays stable between runs.
    minutes = sum(ord(char) for char in entry["key"]) * 7 % 420
    return datetime.combine(day, time(4, 30), tzinfo=timezone.utc) + timedelta(minutes=minutes)


def process_history() -> list[tuple[dict, str]]:
    entries = [e for e in read_json(CANONICAL_DIR / "invoices.json") if e["group"] == "seed"]
    entries.sort(key=_submitted_at)
    results = []
    factory = get_session_factory()
    with session_scope() as session:
        done = set(session.scalars(select(Invoice.file_sha256).where(Invoice.source == "seed")))
    for entry in entries:
        submitted = _submitted_at(entry)
        data = (SAMPLE_DIR / entry["file"]).read_bytes()
        # A restart during seeding carries on from where it stopped.
        if hashlib.sha256(data).hexdigest() in done:
            continue
        with shifted_clock(submitted):
            session = factory()
            try:
                invoice, run = register_document(
                    session, entry["file"].rsplit("/", 1)[-1], data, source="seed", submitted_at=submitted
                )
                invoice_id, run_id = invoice.id, run.id
            finally:
                session.close()
            run_processing(invoice_id, run_id, allow_ai=False)
        with session_scope() as session:
            results.append((entry, session.get(Invoice, invoice_id).status))
    return results


def seed(reset: bool = False) -> list[tuple[dict, str]]:
    get_engine()
    if reset:
        # Everything is rebuilt except the Gemini cache and the usage counter. Keeping the
        # cache means rehearsing never sends the same document twice. Keeping the counter
        # means a reset cannot be used to get round the daily limit.
        drop_rebuildable()
    create_all()
    with session_scope() as session:
        loaded = bool(session.scalar(select(func.count()).select_from(Vendor).where(Vendor.is_demo.is_(True))))
        if not loaded:
            load_procurement(session)
    if not loaded:
        audit.record("procurement.seeded", "Loaded the demonstration vendor master and purchase orders.")
    return process_history()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true", help="drop all data and rebuild it")
    args = parser.parse_args()
    results = seed(reset=args.reset)
    if not results:
        print("Database already seeded. Use --reset to rebuild it.")
        return
    wrong = 0
    for entry, status in results:
        ok = status == entry["expected_outcome"]
        wrong += not ok
        print(f"{'ok ' if ok else 'BAD'} {entry['key']} {status:13} expected {entry['expected_outcome']:13} {entry['title']}")
    print(f"\n{len(results)} invoices processed, {wrong} unexpected outcomes.")


if __name__ == "__main__":
    main()
