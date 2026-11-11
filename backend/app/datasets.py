"""Procurement datasets: whose vendor master and purchase orders an invoice is checked against.

A dataset is one company's procurement data. The demo dataset ships with the app, and a
client can upload their own as a spreadsheet. The browser says which dataset it is
working in with the X-Dataset-Id header; an invoice records the dataset it was uploaded
into, so later processing never depends on what anyone has selected since.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Invoice, POLineItem, ProcurementDataset, PurchaseOrder, Vendor

DEMO_NAME = "Demo company"
DEMO_DESCRIPTION = "Fictional vendors and purchase orders that ship with InvoiceAI. The sample invoices are built for it."
HEADER = "x-dataset-id"


def vendor_key(dataset: ProcurementDataset, code: str) -> str:
    """The internal key for a vendor code. Demo codes are used as they are, so the demo
    data reads naturally; uploaded datasets are prefixed so codes never collide."""
    return code if dataset.source == "demo" else f"ds{dataset.id}-{code}"


def demo_dataset(session: Session) -> ProcurementDataset | None:
    return session.scalar(select(ProcurementDataset).where(ProcurementDataset.source == "demo"))


def ensure_demo_dataset(session: Session) -> ProcurementDataset:
    dataset = demo_dataset(session)
    if dataset is None:
        dataset = ProcurementDataset(name=DEMO_NAME, description=DEMO_DESCRIPTION, source="demo")
        session.add(dataset)
        session.flush()
    return dataset


def default_dataset(session: Session) -> ProcurementDataset:
    """The demo dataset, or the oldest one if the demo was removed. Created if none exist."""
    dataset = demo_dataset(session) or session.scalar(select(ProcurementDataset).order_by(ProcurementDataset.id))
    return dataset or ensure_demo_dataset(session)


def resolve(session: Session, requested: str | int | None) -> ProcurementDataset:
    """The requested dataset if it exists, otherwise the default. An unknown or deleted
    id falls back rather than failing, so a stale browser tab still works."""
    try:
        dataset_id = int(requested) if requested not in (None, "") else None
    except (TypeError, ValueError):
        dataset_id = None
    if dataset_id is not None:
        dataset = session.get(ProcurementDataset, dataset_id)
        if dataset is not None:
            return dataset
    return default_dataset(session)


def counts(session: Session) -> dict[int, dict[str, int]]:
    """Vendors, POs, PO lines and invoices per dataset, in four grouped queries."""
    def grouped(column):
        return dict(session.execute(select(column, func.count()).group_by(column)).all())

    vendors = grouped(Vendor.dataset_id)
    orders = grouped(PurchaseOrder.dataset_id)
    lines = dict(session.execute(
        select(PurchaseOrder.dataset_id, func.count(POLineItem.id))
        .join(POLineItem, POLineItem.po_id == PurchaseOrder.id).group_by(PurchaseOrder.dataset_id)
    ).all())
    invoices = grouped(Invoice.dataset_id)
    ids = set(vendors) | set(orders) | set(invoices)
    return {
        dataset_id: {
            "vendors": vendors.get(dataset_id, 0), "purchase_orders": orders.get(dataset_id, 0),
            "po_lines": lines.get(dataset_id, 0), "invoices": invoices.get(dataset_id, 0),
        }
        for dataset_id in ids
    }
