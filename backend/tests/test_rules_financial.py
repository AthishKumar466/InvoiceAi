from decimal import Decimal

import pytest
from sqlalchemy import select

from app.extraction.schema import ExtractedInvoice, ExtractedLine
from app.models import PurchaseOrder
from app.rules.po_match import PoMatch, match_lines
from app.rules.financial import validate_financials
from app.rules.types import money

D = Decimal


def build(session, number, lines, *, tax=None, subtotal=None, total=None, currency=None, inclusive=None):
    po = session.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == number))
    extracted = [ExtractedLine(line_no=i, sku=sku, description=desc, quantity=D(q), unit_price=D(p),
                               line_total=D(amount)) for i, (sku, desc, q, p, amount) in enumerate(lines, 1)]
    sum_lines = sum((line.line_total for line in extracted), D("0"))
    rate = po.tax_rate_pct
    subtotal_value = D(subtotal) if subtotal is not None else sum_lines
    tax_value = D(tax) if tax is not None else money(subtotal_value * rate / 100)
    data = ExtractedInvoice(
        currency=currency or po.currency, line_items=extracted, subtotal=subtotal_value, tax_total=tax_value,
        total=D(total) if total is not None else subtotal_value + tax_value, tax_inclusive=inclusive,
    )
    match = PoMatch(po=po, method="exact", line_matches=match_lines(extracted, po.line_items), coverage="full")
    return data, match, po


def outcomes(result):
    return {rule.code: rule.outcome for rule in result.rules}


PAPER = ("BL-PAP-A4", "A4 copier paper", "200", "285.00", "57000.00")


def test_clean_invoice_passes_every_check(session):
    data, match, _ = build(session, "PO-2026-0201", [PAPER])
    result = validate_financials(data, match)
    assert set(outcomes(result).values()) == {"pass"}
    assert result.allocation.amount == D("57000.00")


def test_decimal_arithmetic_has_no_float_drift(session):
    """0.1 * 3 is 0.30000000000000004 in floats, and would fail an exact comparison."""
    data, match, _ = build(session, "PO-2026-0201", [("BL-PAP-A4", "A4 paper", "0.1", "3", "0.30")])
    rule = next(r for r in validate_financials(data, match).rules if r.code == "FIN-001")
    assert rule.outcome == "pass" and rule.calculation["lines"][0]["difference"] == "0.00"


def test_wrong_line_arithmetic_is_caught_even_inside_tolerance(session):
    data, match, _ = build(session, "PO-2026-0201", [("BL-PAP-A4", "A4 paper", "200", "285.00", "57100.00")])
    assert outcomes(validate_financials(data, match))["FIN-001"] == "review"


def test_lines_must_add_up_to_subtotal(session):
    data, match, _ = build(session, "PO-2026-0201", [PAPER], subtotal="57500.00")
    assert outcomes(validate_financials(data, match))["FIN-002"] == "review"


def test_wrong_tax_rate_is_caught(session):
    data, match, _ = build(session, "PO-2026-0201", [PAPER], tax="6840.00")
    result = validate_financials(data, match)
    rule = next(r for r in result.rules if r.code == "FIN-003")
    assert rule.outcome == "review"
    assert rule.calculation["expected_tax"] == "10260.00"


def test_missing_tax_is_caught_when_the_po_expects_it(session):
    data, match, _ = build(session, "PO-2026-0201", [PAPER])
    data.tax_total = None
    assert outcomes(validate_financials(data, match))["FIN-003"] == "review"


def test_total_must_equal_subtotal_plus_tax(session):
    data, match, _ = build(session, "PO-2026-0201", [PAPER], total="70000.00")
    assert outcomes(validate_financials(data, match))["FIN-004"] == "review"


@pytest.mark.parametrize("price,expected", [
    ("285.00", "pass"),     # exact
    ("290.70", "info"),     # exactly 2.00%: the tolerance is inclusive
    ("290.72", "review"),   # 2.01%: just outside
    ("279.30", "info"),     # 2% under
    ("279.28", "review"),
])
def test_tolerance_boundaries(session, price, expected):
    amount = str(money(D("200") * D(price)))
    data, match, _ = build(session, "PO-2026-0201", [("BL-PAP-A4", "A4 paper", "200", price, amount)])
    assert outcomes(validate_financials(data, match))["FIN-005"] == expected


def test_variance_shows_expected_actual_absolute_and_percentage(session):
    data, match, _ = build(session, "PO-2026-0201", [("BL-PAP-A4", "A4 paper", "200", "300.00", "60000.00")])
    rule = next(r for r in validate_financials(data, match).rules if r.code == "FIN-008")
    assert rule.calculation == {"expected": "57000.00", "actual": "60000.00", "variance": "3000.00",
                                "variance_pct": "5.26", "tolerance_pct": "2.0000"}


def test_tolerance_is_taken_from_the_po(session):
    """PO-2026-0107 allows 5%, so a 4% difference passes there but would not on a 2% PO."""
    po = session.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == "PO-2026-0107"))
    price = money(po.line_items[1].unit_price * D("1.04"))
    data, match, _ = build(session, "PO-2026-0107",
                           [("LM-PHO-DAY", "Product photography", "3", str(price), str(money(price * 3)))])
    assert outcomes(validate_financials(data, match))["FIN-005"] == "info"


def test_quantity_above_what_remains_is_flagged(session):
    data, match, po = build(session, "PO-2026-0201", [("BL-PAP-A4", "A4 paper", "150", "285.00", "42750.00")])
    po.line_items[0].consumed_quantity = D("100")
    assert outcomes(validate_financials(data, match))["FIN-006"] == "review"


def test_value_above_po_balance_is_flagged(session):
    data, match, po = build(session, "PO-2026-0201", [PAPER])
    po.consumed_amount = D("100000.00")
    assert outcomes(validate_financials(data, match))["FIN-007"] == "review"


def test_tax_inclusive_prices_are_compared_net_of_tax(session):
    gross_unit = money(D("285.00") * D("1.18"))
    gross = money(gross_unit * 200)
    tax = money(gross - gross / D("1.18"))
    data, match, _ = build(session, "PO-2026-0201", [("BL-PAP-A4", "A4 paper", "200", str(gross_unit), str(gross))],
                           subtotal=None, tax=str(tax), total=str(gross), inclusive=True)
    data.subtotal = None
    result = validate_financials(data, match)
    assert outcomes(result)["FIN-005"] == "pass"
    assert outcomes(result)["FIN-003"] == "pass"
    assert result.allocation.amount == D("57000.00")


def test_different_currency_is_not_compared_as_if_it_were_the_same(session):
    data, match, _ = build(session, "PO-2026-0201", [PAPER], currency="USD")
    result = validate_financials(data, match)
    assert outcomes(result)["FIN-007"] == "skipped"
    assert result.allocation is None


def test_no_po_means_no_comparison_and_no_allocation(session):
    data = ExtractedInvoice(currency="INR", total=D("100"), subtotal=D("100"))
    result = validate_financials(data, PoMatch())
    assert outcomes(result)["FIN-008"] == "skipped" and result.allocation is None
