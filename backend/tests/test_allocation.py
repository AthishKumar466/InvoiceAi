"""PO consumption under concurrency, and the exactness of stored values."""
from __future__ import annotations

import threading
from decimal import Decimal

import pytest
from sqlalchemy import select

from app import db
from app.models import POAllocation, POLineItem, PurchaseOrder
from app.rules.allocation import AllocationConflict, commit_allocation, release_allocations
from app.rules.types import AllocationLine, AllocationPlan
from .conftest import process

D = Decimal


def order(session, number="PO-2026-0207"):
    return session.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == number))


def fresh_invoice():
    # D03 stops at review, so it holds no allocation of its own.
    return process("D03", name="placeholder.pdf")


def test_values_survive_the_database_exactly(session):
    po = order(session)
    po.consumed_amount = D("1234567.8912")
    session.commit()
    session.expire_all()
    assert order(session).consumed_amount == D("1234567.8912")


def test_sql_sums_stay_exact(session):
    from sqlalchemy import func

    total = session.scalar(select(func.sum(POLineItem.line_total)).where(POLineItem.po_id == order(session).id))
    assert total == order(session).approved_amount


def test_commit_consumes_line_and_header(session):
    po = order(session)
    line = po.line_items[0]
    invoice_id = fresh_invoice()
    commit_allocation(session, invoice_id, AllocationPlan(po.id, D("1845.00"), [AllocationLine(line.id, D("10"), D("1845.00"))]))
    session.commit()
    session.expire_all()
    assert order(session).consumed_amount == D("1845.00")
    assert order(session).line_items[0].consumed_quantity == D("10")


def test_quantity_ceiling_includes_tolerance_and_no_more(session):
    po = order(session)
    line = po.line_items[0]
    invoice_id = fresh_invoice()
    within = AllocationPlan(po.id, D("100"), [AllocationLine(line.id, D("102"), D("100"))])
    commit_allocation(session, invoice_id, within)
    session.commit()
    beyond = AllocationPlan(po.id, D("1"), [AllocationLine(line.id, D("1"), D("1"))])
    with pytest.raises(AllocationConflict):
        commit_allocation(session, invoice_id, beyond)
    session.rollback()


def test_release_returns_everything(session):
    po = order(session)
    line = po.line_items[0]
    invoice_id = fresh_invoice()
    commit_allocation(session, invoice_id, AllocationPlan(po.id, D("1845.00"), [AllocationLine(line.id, D("10"), D("1845.00"))]))
    session.commit()
    assert release_allocations(session, invoice_id) == D("1845.00")
    session.commit()
    session.expire_all()
    assert order(session).consumed_amount == 0
    assert order(session).line_items[0].consumed_quantity == 0
    assert session.scalar(select(POAllocation).where(POAllocation.invoice_id == invoice_id)).status == "released"


def test_concurrent_invoices_cannot_spend_the_same_balance(procurement):
    """Eight threads race for a line that only has room for two of them."""
    factory = db.get_session_factory()
    setup = factory()
    po = order(setup)
    po_id, line_id = po.id, po.line_items[0].id
    setup.close()
    invoice_id = fresh_invoice()

    results: list[str] = []
    barrier = threading.Barrier(8)

    def worker():
        session = factory()
        plan = AllocationPlan(po_id, D("9225.00"), [AllocationLine(line_id, D("50"), D("9225.00"))])
        barrier.wait()
        try:
            commit_allocation(session, invoice_id, plan)
            session.commit()
            results.append("ok")
        except AllocationConflict:
            session.rollback()
            results.append("conflict")
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results.count("ok") == 2 and results.count("conflict") == 6
    check = factory()
    line = check.get(POLineItem, line_id)
    assert line.consumed_quantity == D("100")
    assert check.get(PurchaseOrder, po_id).consumed_amount == D("18450.00")
    check.close()
