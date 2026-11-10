"""Extraction data models.

GeminiInvoice is the schema sent to the model. Every value is a nullable string,
so money is never rounded through JSON floats and a missing value stays missing.
ExtractedInvoice is the typed result that the rest of the system works with.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class GeminiLineItem(BaseModel):
    description: str | None = Field(None, description="Item description exactly as printed.")
    sku: str | None = Field(None, description="Item code or SKU if printed, otherwise null.")
    quantity: str | None = Field(None, description="Quantity as printed, digits only.")
    unit_price: str | None = Field(None, description="Unit price as printed, digits only.")
    line_total: str | None = Field(None, description="Line amount as printed, digits only.")


class GeminiTaxLine(BaseModel):
    label: str | None = Field(None, description="Tax label as printed, such as CGST or VAT.")
    rate_pct: str | None = Field(None, description="Tax rate as a number, such as 9 for 9%.")
    amount: str | None = Field(None, description="Tax amount as printed, digits only.")


class GeminiInvoice(BaseModel):
    vendor_name: str | None = Field(None, description="Legal name of the seller issuing the invoice.")
    vendor_tax_id: str | None = Field(None, description="The seller's tax ID. Never the buyer's.")
    buyer_name: str | None = Field(None, description="Name of the party being billed.")
    invoice_number: str | None = Field(None, description="Invoice number exactly as printed.")
    invoice_date: str | None = Field(None, description="Invoice date as YYYY-MM-DD.")
    due_date: str | None = Field(None, description="Payment due date as YYYY-MM-DD, null if not printed.")
    po_reference: str | None = Field(None, description="Purchase order reference exactly as printed.")
    currency: str | None = Field(None, description="ISO 4217 code such as INR, USD or EUR.")
    tax_inclusive: bool | None = Field(None, description="True only if prices are stated to include tax.")
    line_items: list[GeminiLineItem] = Field(default_factory=list)
    subtotal: str | None = Field(None, description="Total before tax as printed, digits only.")
    tax_lines: list[GeminiTaxLine] = Field(default_factory=list)
    tax_total: str | None = Field(None, description="Total tax as printed, null if not printed.")
    total: str | None = Field(None, description="Final amount payable as printed, digits only.")
    uncertain_fields: list[str] = Field(
        default_factory=list,
        description="Names of fields you could not read confidently.",
    )


class ExtractedLine(BaseModel):
    line_no: int
    description: str | None = None
    sku: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None


class TaxLine(BaseModel):
    label: str
    rate_pct: Decimal | None = None
    amount: Decimal | None = None


class ExtractedInvoice(BaseModel):
    vendor_name: str | None = None
    vendor_tax_id: str | None = None
    buyer_name: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    po_reference: str | None = None
    currency: str | None = None
    tax_inclusive: bool | None = None
    line_items: list[ExtractedLine] = Field(default_factory=list)
    subtotal: Decimal | None = None
    tax_lines: list[TaxLine] = Field(default_factory=list)
    tax_total: Decimal | None = None
    total: Decimal | None = None
    uncertain_fields: list[str] = Field(default_factory=list)


EvidenceStatus = Literal["verified", "corrected", "weak", "not_found", "missing"]


class FieldEvidence(BaseModel):
    """Where a value was found on the page, independent of how it was extracted."""

    status: EvidenceStatus
    page: int | None = None
    # Normalised to the page, 0 to 1, as x0, y0, x1, y1.
    bbox: list[float] | None = None
    matched_text: str | None = None
    ocr_confidence: float | None = None
