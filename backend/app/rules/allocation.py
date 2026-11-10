"""PO consumption, safe against concurrent invoices.

Each write is a single conditional UPDATE: "add this much, only if the result stays
within the permitted ceiling". The database evaluates that atomically, so two
invoices racing for the last units cannot both succeed. If any line fails, the
exception rolls back the whole transaction, including the decision being recorded.
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..models import POAllocation, POLineItem, PurchaseOrder
from .types import AllocationPlan, money


class AllocationConflict(Exception):
    """The PO no longer has room. The message is safe to show to a reviewer."""


def commit_allocation(session: Session, invoice_id: str, plan: AllocationPlan) -> None:
    po = session.get(PurchaseOrder, plan.po_id)
    factor = 1 + po.tolerance_pct / 100
    ceiling = money(po.approved_amount * factor)

    updated = session.execute(
        update(PurchaseOrder)
        .where(PurchaseOrder.id == po.id, PurchaseOrder.consumed_amount <= ceiling - plan.amount)
        .values(consumed_amount=PurchaseOrder.consumed_amount + plan.amount)
    )
    if updated.rowcount != 1:
        raise AllocationConflict(f"{po.po_number} does not have enough balance left for this invoice.")

    for line in plan.lines:
        po_line = session.get(POLineItem, line.po_line_id)
        line_ceiling = po_line.quantity * factor
        updated = session.execute(
            update(POLineItem)
            .where(POLineItem.id == line.po_line_id,
                   POLineItem.consumed_quantity <= line_ceiling - line.quantity)
            .values(consumed_quantity=POLineItem.consumed_quantity + line.quantity,
                    consumed_amount=POLineItem.consumed_amount + line.amount)
        )
        if updated.rowcount != 1:
            raise AllocationConflict(
                f"Line {po_line.line_no} of {po.po_number} does not have enough quantity left for this invoice."
            )
        session.add(POAllocation(invoice_id=invoice_id, po_id=po.id, po_line_id=line.po_line_id,
                                 quantity=line.quantity, amount=line.amount))
    if not plan.lines:
        session.add(POAllocation(invoice_id=invoice_id, po_id=po.id, amount=plan.amount))
    session.flush()
    session.expire(po)


def release_allocations(session: Session, invoice_id: str) -> Decimal:
    """Returns consumed value to the PO, used when an approved invoice is reprocessed."""
    released = Decimal("0")
    rows = list(session.scalars(
        select(POAllocation).where(POAllocation.invoice_id == invoice_id, POAllocation.status == "committed")
    ))
    po_ids = {row.po_id for row in rows}
    for row in rows:
        row.status = "released"
        released += row.amount
        if row.po_line_id is not None:
            session.execute(
                update(POLineItem).where(POLineItem.id == row.po_line_id).values(
                    consumed_quantity=POLineItem.consumed_quantity - row.quantity,
                    consumed_amount=POLineItem.consumed_amount - row.amount,
                )
            )
    for po_id in po_ids:
        amount = sum((row.amount for row in rows if row.po_id == po_id), Decimal("0"))
        session.execute(
            update(PurchaseOrder).where(PurchaseOrder.id == po_id)
            .values(consumed_amount=PurchaseOrder.consumed_amount - amount)
        )
    session.flush()
    return released
