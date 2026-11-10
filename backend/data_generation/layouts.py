"""Invoice page layouts, drawn directly with ReportLab.

Six deliberately different designs. Real vendors do not agree on labels, date
formats, number formats, table structure or how tax is shown, so neither do these.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas

from .common import BUYER, money

W, H = A4
M = 40
INK = HexColor("#1A2233")
MUTED = HexColor("#5B6577")
RULE = HexColor("#CBD2DC")
FOOTER = "Synthetic demonstration document. Not a real tax invoice."


@dataclass
class Line:
    sku: str | None
    description: str
    unit: str
    quantity: Decimal
    unit_price: Decimal

    @property
    def amount(self) -> Decimal:
        return money(self.quantity * self.unit_price)


@dataclass
class Spec:
    key: str
    group: str
    filename: str
    title: str
    vendor: dict
    number: str | None
    invoice_date: date
    due_date: date | None
    po_ref: str | None
    currency: str
    lines: list[Line]
    tax_rate: Decimal
    tax_style: str
    layout: str
    expected_outcome: str
    expected_reason: str
    labels: dict = field(default_factory=dict)
    inclusive: bool = False
    stamp: str | None = None
    scanned: bool = False
    obscure_number: bool = False
    copy_of: str | None = None
    terms_page: bool = False
    upload_after: list[str] = field(default_factory=list)
    days_to_submit: int = 2

    @property
    def subtotal(self) -> Decimal:
        return money(sum(line.amount for line in self.lines))

    @property
    def tax_parts(self) -> list[tuple[str, Decimal]]:
        """Printed tax lines. For inclusive invoices the tax sits inside the total."""
        rate = self.tax_rate
        if self.inclusive:
            gross = self.subtotal
            return [(f"Includes GST @ {_pct(rate)}%", money(gross - gross / (1 + rate / 100)))]
        base = self.subtotal
        if self.tax_style == "cgst_sgst":
            half = rate / 2
            part = money(base * half / 100)
            return [(f"CGST @ {_pct(half)}%", part), (f"SGST @ {_pct(half)}%", part)]
        if self.tax_style == "igst":
            return [(f"IGST @ {_pct(rate)}%", money(base * rate / 100))]
        if self.tax_style == "gst":
            return [(f"GST ({_pct(rate)}%)", money(base * rate / 100))]
        if self.tax_style == "vat_rc":
            return [("VAT 0% (reverse charge)", Decimal("0.00"))]
        return []

    @property
    def tax_total(self) -> Decimal:
        return money(sum(amount for _, amount in self.tax_parts))

    @property
    def total(self) -> Decimal:
        return self.subtotal if self.inclusive else money(self.subtotal + self.tax_total)


def _pct(value: Decimal) -> str:
    return f"{value:f}".rstrip("0").rstrip(".") if "." in f"{value:f}" else f"{value:f}"


def fmt_indian(value: Decimal) -> str:
    sign = "-" if value < 0 else ""
    whole, frac = f"{abs(value):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{sign}{whole}.{frac}"


def fmt_western(value: Decimal) -> str:
    return f"{value:,.2f}"


def fmt_european(value: Decimal) -> str:
    return f"{value:,.2f}".replace(",", "#").replace(".", ",").replace("#", ".")


def fmt_quantity(value: Decimal) -> str:
    return _pct(value)


def _text(c, x, y, value, font="Helvetica", size=9, colour=INK):
    c.setFont(font, size)
    c.setFillColor(colour)
    c.drawString(x, y, value)


def _right(c, x, y, value, font="Helvetica", size=9, colour=INK):
    c.setFont(font, size)
    c.setFillColor(colour)
    c.drawRightString(x, y, value)


def _rule(c, x1, y, x2, colour=RULE, width=0.6):
    c.setStrokeColor(colour)
    c.setLineWidth(width)
    c.line(x1, y, x2, y)


def _footer(c, spec: Spec):
    _text(c, M, 26, FOOTER, size=6.5, colour=MUTED)
    if spec.stamp:
        _right(c, W - M, 26, spec.stamp, "Helvetica-Bold", 7, MUTED)


def _buyer_block(c, x, y, title="Bill To", title_font="Helvetica-Bold", size=9):
    _text(c, x, y, title, title_font, size, MUTED)
    y -= 13
    _text(c, x, y, BUYER["name"], "Helvetica-Bold", size)
    for line in BUYER["address"]:
        y -= 11.5
        _text(c, x, y, line, size=size - 0.5)
    y -= 11.5
    _text(c, x, y, f"GSTIN: {BUYER['tax_id']}", size=size - 0.5)
    return y


def _table(c, y, columns, rows, *, font="Helvetica", size=8.6, row_gap=6, header_fill=None,
           header_colour=INK, box=False, rule=True):
    """columns: (title, width, align). A cell is text or (text, secondary text)."""
    total = sum(col[1] for col in columns)
    head_h = 20
    if header_fill is not None:
        c.setFillColor(header_fill)
        c.rect(M, y - head_h + 5, total, head_h, fill=1, stroke=0)
    x = M
    for title, width, align in columns:
        if align == "r":
            _right(c, x + width - 5, y - 9, title, "Helvetica-Bold", size - 0.3, header_colour)
        else:
            _text(c, x + 5, y - 9, title, "Helvetica-Bold", size - 0.3, header_colour)
        x += width
    y -= head_h
    if header_fill is None:
        _rule(c, M, y + 5, M + total, INK, 0.9)
    for row in rows:
        wrapped, extra = [], 0
        for (title, width, align), cell in zip(columns, row):
            secondary = None
            if isinstance(cell, tuple):
                cell, secondary = cell
            lines = simpleSplit(cell, font, size, width - 10) if align == "l" else [cell]
            wrapped.append((lines, secondary))
            extra = max(extra, len(lines) + (1 if secondary else 0))
        height = extra * (size + 2.4) + row_gap
        x = M
        for (title, width, align), (lines, secondary) in zip(columns, wrapped):
            line_y = y - size
            for line in lines:
                if align == "r":
                    _right(c, x + width - 5, line_y, line, font, size)
                else:
                    _text(c, x + 5, line_y, line, font, size)
                line_y -= size + 2.4
            if secondary:
                _text(c, x + 5, line_y, secondary, font, size - 1.6, MUTED)
            x += width
        y -= height
        if rule:
            _rule(c, M, y + 3, M + total, RULE, 0.4)
    if box:
        c.setStrokeColor(RULE)
        c.setLineWidth(0.6)
    return y


def _totals(c, y, rows, *, x_label, x_value=W - M, size=9, final_font="Helvetica-Bold",
            final_size=10.5, final_rule=True):
    for index, (label, value) in enumerate(rows):
        final = index == len(rows) - 1
        if final and final_rule:
            _rule(c, x_label, y + 11, x_value, INK, 0.8)
        font = final_font if final else "Helvetica"
        font_size = final_size if final else size
        _text(c, x_label, y, label, font, font_size)
        _right(c, x_value, y, value, font, font_size)
        y -= 15 if not final else 18
    return y


def _bank(c, y, spec: Spec, label="Payment details"):
    _text(c, M, y, label, "Helvetica-Bold", 8, MUTED)
    _text(c, M, y - 11, f"Beneficiary: {spec.vendor['name']}", size=7.8)
    _text(c, M, y - 21, "Bank: Demonstration Bank, Branch 0042  |  Account 0000 0000 4417", size=7.8)


def render_classic(c: Canvas, s: Spec):
    """Coloured band, ruled table, separate CGST and SGST. Dates dd/mm/yyyy."""
    colour = HexColor(s.vendor["brand_colour"])
    lab = {"number": "Invoice No.", "date": "Invoice Date", "due": "Due Date", "po": "PO Number",
           "title": "TAX INVOICE"} | s.labels
    c.setFillColor(colour)
    c.rect(0, H - 96, W, 96, fill=1, stroke=0)
    _text(c, M, H - 40, s.vendor["name"], "Helvetica-Bold", 16, white)
    _text(c, M, H - 56, ", ".join(s.vendor["address_lines"]), size=8.2, colour=white)
    _text(c, M, H - 68, f"GSTIN: {s.vendor['tax_id']}", size=8.2, colour=white)
    _text(c, M, H - 80, f"{s.vendor['contact_email']}  |  {s.vendor['phone']}", size=8.2, colour=white)
    _right(c, W - M, H - 42, lab["title"], "Helvetica-Bold", 15, white)

    y = H - 124
    _buyer_block(c, M, y)
    meta = [(lab["number"], s.number), (lab["date"], s.invoice_date.strftime("%d/%m/%Y"))]
    if s.due_date:
        meta.append((lab["due"], s.due_date.strftime("%d/%m/%Y")))
    if s.po_ref:
        meta.append((lab["po"], s.po_ref))
    meta.append(("Currency", s.currency))
    my = y
    for label, value in meta:
        _text(c, 340, my, f"{label}:", "Helvetica-Bold", 9, MUTED)
        _text(c, 425, my, value or "", "Helvetica-Bold", 9)
        my -= 15

    y -= 94
    columns = [("#", 24, "l"), ("Item Code", 76, "l"), ("Description", 205, "l"),
               ("Qty", 50, "r"), ("Unit Price", 75, "r"), ("Amount", 85, "r")]
    rows = [[str(i), ln.sku or "", ln.description, fmt_quantity(ln.quantity),
             fmt_indian(ln.unit_price), fmt_indian(ln.amount)]
            for i, ln in enumerate(s.lines, start=1)]
    y = _table(c, y, columns, rows, header_fill=colour, header_colour=white)
    y -= 12
    totals = [("Subtotal", fmt_indian(s.subtotal))]
    totals += [(label, fmt_indian(value)) for label, value in s.tax_parts]
    totals.append((f"Grand Total ({s.currency})", fmt_indian(s.total)))
    y = _totals(c, y, totals, x_label=345)
    _bank(c, max(y - 14, 92), s)
    _footer(c, s)


def render_modern(c: Canvas, s: Spec):
    """Minimal, stacked labels above values, SKU beneath the description. Long dates."""
    colour = HexColor(s.vendor["brand_colour"])
    _text(c, M, H - 58, s.vendor["name"], "Helvetica-Bold", 18, colour)
    _text(c, M, H - 74, ", ".join(s.vendor["address_lines"]), size=8.3, colour=MUTED)
    _text(c, M, H - 86, f"GSTIN {s.vendor['tax_id']}  |  {s.vendor['contact_email']}", size=8.3, colour=MUTED)
    _right(c, W - M, H - 58, "Invoice", "Helvetica", 22, INK)
    _rule(c, M, H - 100, W - M, colour, 1.6)

    y = H - 122
    cells = [("INVOICE NUMBER", s.number or ""),
             ("ISSUE DATE", s.invoice_date.strftime("%B %d, %Y"))]
    if s.due_date:
        cells.append(("PAYMENT DUE", s.due_date.strftime("%B %d, %Y")))
    if s.po_ref:
        cells.append(("PURCHASE ORDER", s.po_ref))
    x = M
    for label, value in cells:
        _text(c, x, y, label, "Helvetica-Bold", 7.2, MUTED)
        _text(c, x, y - 13, value, "Helvetica-Bold", 10)
        x += 129

    y -= 42
    y = _buyer_block(c, M, y, "BILLED TO", size=8.8) - 26
    columns = [("Description", 285, "l"), ("Qty", 50, "r"), ("Rate", 85, "r"), ("Amount", 95, "r")]
    rows = [[(ln.description, ln.sku), fmt_quantity(ln.quantity), fmt_western(ln.unit_price),
             fmt_western(ln.amount)] for ln in s.lines]
    y = _table(c, y, columns, rows, size=9, row_gap=9)
    y -= 12
    totals = [("Subtotal", f"{s.currency} {fmt_western(s.subtotal)}")]
    totals += [(label, f"{s.currency} {fmt_western(value)}") for label, value in s.tax_parts]
    totals.append(("Total Due", f"{s.currency} {fmt_western(s.total)}"))
    y = _totals(c, y, totals, x_label=330, final_size=11.5)
    _bank(c, max(y - 14, 92), s, "Remit to")
    _footer(c, s)


def render_compact(c: Canvas, s: Spec):
    """Dense trade invoice with an HSN column, Rs. prefix and dd-Mon-yyyy dates."""
    _text(c, M, H - 44, s.vendor["name"].upper(), "Helvetica-Bold", 13)
    _text(c, M, H - 57, ", ".join(s.vendor["address_lines"]), size=7.8)
    _text(c, M, H - 68, f"GSTIN/UIN: {s.vendor['tax_id']}    Tel: {s.vendor['phone']}", size=7.8)
    _right(c, W - M, H - 44, "TAX INVOICE", "Helvetica-Bold", 11)
    _rule(c, M, H - 76, W - M, INK, 1.0)

    y = H - 92
    pairs = [("Bill No.", s.number or ""), ("Dated", s.invoice_date.strftime("%d-%b-%Y"))]
    if s.due_date:
        pairs.append(("Due On", s.due_date.strftime("%d-%b-%Y")))
    if s.po_ref:
        pairs.append(("Your Order Ref", s.po_ref))
    my = y
    for label, value in pairs:
        _text(c, 330, my, f"{label} : {value}", "Helvetica", 8.6)
        my -= 12.5
    _text(c, M, y, "Buyer:", "Helvetica-Bold", 8.4)
    _text(c, M, y - 12, BUYER["name"], "Helvetica-Bold", 8.6)
    by = y - 24
    for line in BUYER["address"]:
        _text(c, M, by, line, size=8)
        by -= 10.5
    _text(c, M, by, f"GSTIN/UIN: {BUYER['tax_id']}", size=8)

    y -= 76
    columns = [("Sl", 22, "l"), ("Particulars", 215, "l"), ("HSN", 48, "l"), ("Qty", 50, "r"),
               ("Rate", 75, "r"), ("Amt", 105, "r")]
    rows = [[str(i), ln.description, _hsn(ln), fmt_quantity(ln.quantity),
             fmt_indian(ln.unit_price), fmt_indian(ln.amount)]
            for i, ln in enumerate(s.lines, start=1)]
    y = _table(c, y, columns, rows, size=8.2, row_gap=4, header_fill=HexColor("#E7EAEE"))
    y -= 10
    totals = [("Taxable Value", f"Rs. {fmt_indian(s.subtotal)}")]
    totals += [(label, f"Rs. {fmt_indian(value)}") for label, value in s.tax_parts]
    totals.append(("Invoice Total", f"Rs. {fmt_indian(s.total)}"))
    y = _totals(c, y, totals, x_label=345, size=8.6, final_size=10)
    _text(c, M, max(y - 12, 104), "E. & O.E.  Subject to Bengaluru jurisdiction.", size=7.4, colour=MUTED)
    _bank(c, max(y - 28, 88), s, "Bank details")
    _footer(c, s)


def _hsn(line: Line) -> str:
    return str(4800 + sum(ord(ch) for ch in (line.sku or "x")) % 90)


def render_us_style(c: Canvas, s: Spec):
    """US commercial invoice: mm/dd/yyyy, Unit Cost, Balance Due, no tax line."""
    colour = HexColor(s.vendor["brand_colour"])
    _right(c, W - M, H - 58, "INVOICE", "Helvetica-Bold", 26, colour)
    _text(c, M, H - 50, s.vendor["name"], "Helvetica-Bold", 14)
    ty = H - 64
    for line in s.vendor["address_lines"]:
        _text(c, M, ty, line, size=8.6, colour=MUTED)
        ty -= 11.5
    _text(c, M, ty, f"Tax ID: {s.vendor['tax_id']}", size=8.6, colour=MUTED)

    y = H - 134
    _buyer_block(c, M, y, "Bill To")
    meta = [("Invoice #", s.number or ""), ("Invoice Date", s.invoice_date.strftime("%m/%d/%Y"))]
    if s.due_date:
        meta.append(("Due Date", s.due_date.strftime("%m/%d/%Y")))
    if s.po_ref:
        meta.append(("P.O. #", s.po_ref))
    my = y
    for label, value in meta:
        _text(c, 350, my, label, "Helvetica-Bold", 9)
        _right(c, W - M, my, value, size=9)
        my -= 15

    y -= 92
    columns = [("Item", 84, "l"), ("Description", 216, "l"), ("Qty", 45, "r"),
               ("Unit Cost", 80, "r"), ("Line Total", 90, "r")]
    rows = [[ln.sku or "", ln.description, fmt_quantity(ln.quantity),
             f"${fmt_western(ln.unit_price)}", f"${fmt_western(ln.amount)}"] for ln in s.lines]
    y = _table(c, y, columns, rows, size=8.8, header_fill=colour, header_colour=white)
    y -= 12
    totals = [("Subtotal", f"${fmt_western(s.subtotal)}"), ("Tax", "$0.00"),
              (f"Balance Due ({s.currency})", f"${fmt_western(s.total)}")]
    y = _totals(c, y, totals, x_label=350, final_size=11)
    _bank(c, max(y - 14, 92), s, "Wire instructions")
    _footer(c, s)


def render_eu_style(c: Canvas, s: Spec):
    """German letterhead: dd.mm.yyyy, 1.234,56 number format, reverse charge VAT."""
    _text(c, M, H - 52, s.vendor["name"], "Helvetica-Bold", 15)
    _text(c, M, H - 66, " . ".join(s.vendor["address_lines"]), size=8.2, colour=MUTED)
    _text(c, M, H - 77, f"VAT ID: {s.vendor['tax_id']}", size=8.2, colour=MUTED)
    _rule(c, M, H - 86, W - M, INK, 0.8)

    y = H - 112
    _buyer_block(c, M, y, "Invoice to")
    _text(c, 350, y, "INVOICE", "Helvetica-Bold", 14)
    meta = [("Invoice No.", s.number or ""), ("Date", s.invoice_date.strftime("%d.%m.%Y"))]
    if s.due_date:
        meta.append(("Payable by", s.due_date.strftime("%d.%m.%Y")))
    if s.po_ref:
        meta.append(("Customer PO", s.po_ref))
    my = y - 18
    for label, value in meta:
        _text(c, 350, my, f"{label}:", size=9, colour=MUTED)
        _right(c, W - M, my, value, "Helvetica-Bold", 9)
        my -= 14

    y -= 96
    columns = [("Pos.", 30, "l"), ("Art. No.", 72, "l"), ("Description", 203, "l"), ("Qty", 40, "r"),
               ("Unit Price", 80, "r"), ("Total", 90, "r")]
    rows = [[str(i), ln.sku or "", ln.description, fmt_quantity(ln.quantity),
             fmt_european(ln.unit_price), fmt_european(ln.amount)]
            for i, ln in enumerate(s.lines, start=1)]
    y = _table(c, y, columns, rows, size=8.6, header_fill=HexColor("#E5E7EB"))
    y -= 12
    totals = [("Net amount", f"{fmt_european(s.subtotal)} EUR")]
    totals += [(label, f"{fmt_european(value)} EUR") for label, value in s.tax_parts]
    totals.append(("Invoice total", f"{fmt_european(s.total)} EUR"))
    y = _totals(c, y, totals, x_label=340)
    _bank(c, max(y - 14, 92), s, "Bank transfer")
    _footer(c, s)


def render_inclusive(c: Canvas, s: Spec):
    """Prices include GST, so the printed tax is only a memo line inside the total."""
    colour = HexColor(s.vendor["brand_colour"])
    c.setFillColor(colour)
    c.rect(0, 0, 14, H, fill=1, stroke=0)
    _text(c, M, H - 54, s.vendor["name"], "Helvetica-Bold", 17)
    _text(c, M, H - 68, ", ".join(s.vendor["address_lines"]), size=8.3, colour=MUTED)
    _text(c, M, H - 80, f"GSTIN {s.vendor['tax_id']}", size=8.3, colour=MUTED)

    y = H - 112
    _buyer_block(c, M, y, "Client", size=8.8)
    meta = [("Invoice No", s.number or ""), ("Date", s.invoice_date.strftime("%d %b %Y"))]
    if s.due_date:
        meta.append(("Due", s.due_date.strftime("%d %b %Y")))
    if s.po_ref:
        meta.append(("PO Ref", s.po_ref))
    my = y
    for label, value in meta:
        _text(c, 350, my, f"{label}:", size=9, colour=MUTED)
        _right(c, W - M, my, value, "Helvetica-Bold", 9)
        my -= 15

    y -= 92
    columns = [("Service", 285, "l"), ("Qty", 45, "r"), ("Rate (incl. GST)", 90, "r"),
               ("Amount (incl. GST)", 95, "r")]
    rows = [[(ln.description, ln.sku), fmt_quantity(ln.quantity), fmt_indian(ln.unit_price),
             fmt_indian(ln.amount)] for ln in s.lines]
    y = _table(c, y, columns, rows, size=8.8, row_gap=8)
    y -= 12
    label, value = s.tax_parts[0]
    y = _totals(c, y, [("Total (incl. GST)", f"{s.currency} {fmt_indian(s.total)}")],
                x_label=330, final_size=11)
    _text(c, 330, y + 2, f"{label}: {s.currency} {fmt_indian(value)}", size=8.2, colour=MUTED)
    _bank(c, max(y - 26, 92), s)
    _footer(c, s)


RENDERERS = {
    "classic": render_classic,
    "modern": render_modern,
    "compact": render_compact,
    "us_style": render_us_style,
    "eu_style": render_eu_style,
    "inclusive": render_inclusive,
}


TERMS = [
    "Payment is due within the period shown on the invoice. Overdue balances may attract interest",
    "at 1.5% per month. Total liability under this agreement shall not exceed fees paid in the",
    "preceding 12 months. Tax treatment follows the law of the place of supply.",
    "",
    "Service credits of up to 10% apply where monthly availability falls below 99.5%. Credits are",
    "applied to the next invoice and are not refundable in cash. Data is retained for 30 days",
    "after termination. Invoice disputes must be raised within 15 days of the invoice date.",
]


def render_terms(c: Canvas, spec: Spec) -> None:
    """A second page of small print. Its numbers must not be mistaken for totals."""
    _text(c, M, H - 54, "Terms and conditions", "Helvetica-Bold", 13)
    _text(c, M, H - 70, spec.vendor["name"], size=8.6, colour=MUTED)
    y = H - 100
    for line in TERMS:
        _text(c, M, y, line, size=9)
        y -= 14
    _footer(c, spec)


def render_pdf(spec: Spec) -> bytes:
    """Draws one invoice. invariant=1 removes timestamps so output is reproducible."""
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4, invariant=1, pageCompression=1)
    canvas.setTitle(f"Invoice {spec.number or spec.key}")
    canvas.setAuthor("InvoiceAI synthetic dataset")
    RENDERERS[spec.layout](canvas, spec)
    canvas.showPage()
    if spec.terms_page:
        render_terms(canvas, spec)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()
