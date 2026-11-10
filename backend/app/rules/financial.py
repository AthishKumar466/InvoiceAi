"""Financial validation. All arithmetic is Decimal.

Two different questions are asked. Does the invoice agree with itself? Does it agree
with the purchase order? The tolerance applies only to the second: an invoice whose
own sums are wrong is not "close enough", it is wrong.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..extraction.schema import ExtractedInvoice
from ..models import PurchaseOrder
from .po_match import (
    LineMatch,
    PoMatch,
    net_line_amount,
    net_unit_price,
    remaining_amount,
    remaining_quantity,
)
from .types import (
    INFO,
    PASS,
    REVIEW,
    SKIPPED,
    AllocationLine,
    AllocationPlan,
    RuleResult,
    fmt,
    money,
    pct,
    trim,
)

STAGE = "financial_validation"
ROUNDING = Decimal("0.05")
ZERO = Decimal("0")


@dataclass
class FinancialResult:
    rules: list[RuleResult] = field(default_factory=list)
    calculations: dict = field(default_factory=dict)
    allocation: AllocationPlan | None = None


def _s(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _line_arithmetic(data: ExtractedInvoice) -> RuleResult:
    code, name = "FIN-001", "Line arithmetic"
    rows, wrong, incomplete = [], [], []
    for line in data.line_items:
        if line.quantity is None or line.unit_price is None or line.line_total is None:
            incomplete.append(line.line_no)
            continue
        expected = money(line.quantity * line.unit_price)
        difference = line.line_total - expected
        rows.append({"line": line.line_no, "quantity": _s(line.quantity), "unit_price": _s(line.unit_price),
                     "expected": _s(expected), "actual": _s(line.line_total), "difference": _s(difference)})
        if abs(difference) > ROUNDING:
            wrong.append((line.line_no, expected, line.line_total))
    calculation = {"lines": rows}
    if wrong:
        text = "; ".join(f"line {n} should be {fmt(e)} but shows {fmt(a)}" for n, e, a in wrong)
        return RuleResult(code, name, STAGE, REVIEW, f"Quantity times unit price does not add up: {text}.",
                          calculation=calculation)
    if incomplete:
        lines = ", ".join(str(n) for n in incomplete)
        return RuleResult(code, name, STAGE, REVIEW,
                          f"Line {lines} could not be checked because a quantity, price or amount is missing.",
                          calculation=calculation)
    if not rows:
        return RuleResult(code, name, STAGE, SKIPPED, "There are no line items to check.")
    return RuleResult(code, name, STAGE, PASS, "Quantity times unit price is correct on every line.",
                      calculation=calculation)


def _lines_to_subtotal(data: ExtractedInvoice) -> RuleResult:
    code, name = "FIN-002", "Lines add up"
    amounts = [line.line_total for line in data.line_items]
    if not amounts or any(amount is None for amount in amounts):
        return RuleResult(code, name, STAGE, SKIPPED, "Line amounts are incomplete, so this was not checked.")
    lines_sum = sum(amounts, ZERO)
    target = data.total if data.tax_inclusive else data.subtotal
    label = "total" if data.tax_inclusive else "subtotal"
    calculation = {"sum_of_lines": _s(lines_sum), label: _s(target),
                   "difference": _s(None if target is None else target - lines_sum)}
    if target is None:
        return RuleResult(code, name, STAGE, REVIEW, f"The invoice shows no {label} to compare the lines against.",
                          calculation=calculation)
    if abs(target - lines_sum) > ROUNDING:
        return RuleResult(code, name, STAGE, REVIEW,
                          f"Line items add up to {fmt(lines_sum, data.currency)} but the {label} shows "
                          f"{fmt(target, data.currency)}.", calculation=calculation)
    return RuleResult(code, name, STAGE, PASS, f"Line items add up to the {label}.", calculation=calculation)


def _tax(data: ExtractedInvoice, po: PurchaseOrder | None, comparable: bool) -> RuleResult:
    code, name = "FIN-003", "Tax"
    if po is not None and comparable:
        rate = po.tax_rate_pct
        rate_source = po.po_number
    else:
        printed = [tax.rate_pct for tax in data.tax_lines if tax.rate_pct is not None]
        if not printed:
            return RuleResult(code, name, STAGE, SKIPPED, "No tax rate is available to check against.")
        # Inclusive invoices print the rate once, not as parts of a sum.
        rate = printed[0] if data.tax_inclusive else sum(printed, ZERO)
        rate_source = "the rates printed on the invoice"

    if data.tax_inclusive:
        gross = data.total
        if gross is None:
            return RuleResult(code, name, STAGE, SKIPPED, "No total is available to derive the tax from.")
        expected = money(gross - gross / (1 + rate / 100))
        base = gross
    else:
        base = data.subtotal
        if base is None:
            return RuleResult(code, name, STAGE, SKIPPED, "No subtotal is available to calculate tax on.")
        expected = money(base * rate / 100)

    actual = data.tax_total
    calculation = {"base": _s(base), "rate_pct": _s(rate), "rate_source": rate_source,
                   "expected_tax": _s(expected), "actual_tax": _s(actual), "tax_inclusive": bool(data.tax_inclusive)}
    if actual is None:
        if expected == ZERO:
            return RuleResult(code, name, STAGE, PASS, "No tax is due and none was charged.", calculation=calculation)
        if data.tax_inclusive:
            return RuleResult(code, name, STAGE, INFO,
                              f"Prices are tax-inclusive and no tax amount is printed. At {trim(rate)}% it would be "
                              f"{fmt(expected, data.currency)}.", calculation=calculation)
        return RuleResult(code, name, STAGE, REVIEW,
                          f"No tax is shown, but {trim(rate)}% ({fmt(expected, data.currency)}) was expected.",
                          calculation=calculation)
    calculation["difference"] = _s(actual - expected)
    if abs(actual - expected) > ROUNDING:
        return RuleResult(code, name, STAGE, REVIEW,
                          f"Tax charged is {fmt(actual, data.currency)}, but {trim(rate)}% from {rate_source} gives "
                          f"{fmt(expected, data.currency)}.", calculation=calculation)
    return RuleResult(code, name, STAGE, PASS,
                      f"Tax of {fmt(actual, data.currency)} is correct at {trim(rate)}%.", calculation=calculation)


def _total(data: ExtractedInvoice) -> RuleResult:
    code, name = "FIN-004", "Invoice total"
    if data.total is None:
        return RuleResult(code, name, STAGE, REVIEW, "The invoice total could not be read.")
    if data.tax_inclusive:
        return RuleResult(code, name, STAGE, PASS, "The total includes tax, as the invoice states.",
                          calculation={"total": _s(data.total)})
    if data.subtotal is None:
        return RuleResult(code, name, STAGE, SKIPPED, "No subtotal is available to check the total against.")
    tax = data.tax_total or ZERO
    expected = data.subtotal + tax
    calculation = {"subtotal": _s(data.subtotal), "tax": _s(tax), "expected_total": _s(expected),
                   "actual_total": _s(data.total), "difference": _s(data.total - expected)}
    if abs(data.total - expected) > ROUNDING:
        return RuleResult(code, name, STAGE, REVIEW,
                          f"Subtotal plus tax gives {fmt(expected, data.currency)}, but the total shows "
                          f"{fmt(data.total, data.currency)}.", calculation=calculation)
    return RuleResult(code, name, STAGE, PASS, "Subtotal plus tax equals the total.", calculation=calculation)


def _unit_prices(data, matches: list[LineMatch], po: PurchaseOrder) -> RuleResult:
    code, name = "FIN-005", "Unit prices against PO"
    tolerance = po.tolerance_pct
    rows, over, within = [], [], []
    for match in matches:
        if match.po_line is None:
            continue
        actual = net_unit_price(match.line, data, po.tax_rate_pct)
        if actual is None:
            continue
        expected = match.po_line.unit_price
        variance = actual - expected
        variance_pct = pct(variance / expected * 100) if expected else ZERO
        row = {"line": match.line.line_no, "description": match.po_line.description,
               "expected": _s(expected), "actual": _s(actual), "variance": _s(money(variance)),
               "variance_pct": _s(variance_pct), "tolerance_pct": _s(tolerance)}
        rows.append(row)
        if abs(variance_pct) > tolerance:
            over.append(row)
        elif variance != ZERO:
            within.append(row)
    calculation = {"tolerance_pct": _s(tolerance), "lines": rows}
    if not rows:
        return RuleResult(code, name, STAGE, SKIPPED, "No matched lines have a price to compare.")
    currency = po.currency
    if over:
        text = "; ".join(
            f"{r['description']} is {fmt(Decimal(r['actual']), currency)} against {fmt(Decimal(r['expected']), currency)} "
            f"on the PO ({_signed(r['variance_pct'])}%)" for r in over
        )
        return RuleResult(code, name, STAGE, REVIEW,
                          f"Outside the {trim(tolerance)}% tolerance: {text}.", calculation=calculation)
    if within:
        text = "; ".join(f"{r['description']} {_signed(r['variance_pct'])}%" for r in within)
        return RuleResult(code, name, STAGE, INFO,
                          f"Price differences are within the {trim(tolerance)}% tolerance: {text}.",
                          calculation=calculation)
    return RuleResult(code, name, STAGE, PASS, "Every unit price matches the PO exactly.", calculation=calculation)


def _signed(value: str) -> str:
    number = Decimal(value)
    return f"{'+' if number > 0 else ''}{trim(number)}"


def _quantities(matches: list[LineMatch], po: PurchaseOrder) -> RuleResult:
    code, name = "FIN-006", "Quantities against PO"
    factor = 1 + po.tolerance_pct / 100
    rows, over = [], []
    for match in matches:
        if match.po_line is None or match.line.quantity is None:
            continue
        line = match.po_line
        remaining = remaining_quantity(line)
        permitted = line.quantity * factor - line.consumed_quantity
        row = {"line": match.line.line_no, "description": line.description, "ordered": _s(line.quantity),
               "already_billed": _s(line.consumed_quantity), "remaining": _s(remaining),
               "this_invoice": _s(match.line.quantity), "permitted": _s(permitted)}
        rows.append(row)
        if match.line.quantity > permitted:
            over.append(row)
    calculation = {"tolerance_pct": _s(po.tolerance_pct), "lines": rows}
    if not rows:
        return RuleResult(code, name, STAGE, SKIPPED, "No matched lines have a quantity to compare.")
    if over:
        text = "; ".join(
            f"{r['description']}: billing {trim(Decimal(r['this_invoice']))} with "
            f"{trim(Decimal(r['remaining']))} of {trim(Decimal(r['ordered']))} remaining" for r in over
        )
        return RuleResult(code, name, STAGE, REVIEW, f"Exceeds the quantity left on the PO. {text}.",
                          calculation=calculation)
    return RuleResult(code, name, STAGE, PASS, "All quantities fit within what remains on the PO.",
                      calculation=calculation)


def _balance(net_amount: Decimal, po: PurchaseOrder) -> RuleResult:
    code, name = "FIN-007", "PO balance"
    ceiling = po.approved_amount * (1 + po.tolerance_pct / 100)
    remaining = po.approved_amount - po.consumed_amount
    permitted = money(ceiling - po.consumed_amount)
    calculation = {"approved": _s(po.approved_amount), "already_consumed": _s(po.consumed_amount),
                   "remaining": _s(remaining), "tolerance_pct": _s(po.tolerance_pct),
                   "permitted_with_tolerance": _s(permitted), "this_invoice_net": _s(net_amount),
                   "remaining_after": _s(remaining - net_amount)}
    if net_amount > permitted:
        return RuleResult(code, name, STAGE, REVIEW,
                          f"This invoice ({fmt(net_amount, po.currency)} before tax) exceeds the "
                          f"{fmt(remaining, po.currency)} left on {po.po_number}.", calculation=calculation)
    return RuleResult(code, name, STAGE, PASS,
                      f"{fmt(net_amount, po.currency)} fits within the {fmt(remaining, po.currency)} left on "
                      f"{po.po_number}.", calculation=calculation)


def _overall(net_amount: Decimal, expected: Decimal, po: PurchaseOrder) -> RuleResult:
    code, name = "FIN-008", "Overall variance"
    variance = net_amount - expected
    variance_pct = pct(variance / expected * 100) if expected else ZERO
    calculation = {"expected": _s(expected), "actual": _s(net_amount), "variance": _s(money(variance)),
                   "variance_pct": _s(variance_pct), "tolerance_pct": _s(po.tolerance_pct)}
    if expected == ZERO:
        return RuleResult(code, name, STAGE, SKIPPED, "Nothing on this invoice could be priced from the PO.",
                          calculation=calculation)
    summary = (f"Expected {fmt(expected, po.currency)} from PO prices, invoiced {fmt(net_amount, po.currency)}: "
               f"a difference of {fmt(variance, po.currency)} ({_signed(str(variance_pct))}%)")
    if abs(variance_pct) > po.tolerance_pct:
        return RuleResult(code, name, STAGE, REVIEW, f"{summary}, outside the {trim(po.tolerance_pct)}% tolerance.",
                          calculation=calculation)
    if variance != ZERO:
        return RuleResult(code, name, STAGE, INFO, f"{summary}, within the {trim(po.tolerance_pct)}% tolerance.",
                          calculation=calculation)
    return RuleResult(code, name, STAGE, PASS, "Invoiced value matches PO prices exactly.", calculation=calculation)


def validate_financials(data: ExtractedInvoice, match: PoMatch) -> FinancialResult:
    po = match.po
    comparable = po is not None and data.currency == po.currency
    result = FinancialResult()
    result.rules += [_line_arithmetic(data), _lines_to_subtotal(data), _tax(data, po, comparable), _total(data)]

    for code, label in (("FIN-005", "Unit prices against PO"), ("FIN-006", "Quantities against PO"),
                        ("FIN-007", "PO balance"), ("FIN-008", "Overall variance")):
        if po is None:
            result.rules.append(RuleResult(code, label, STAGE, SKIPPED, "Not checked, because no PO was identified."))
        elif not comparable:
            result.rules.append(RuleResult(code, label, STAGE, SKIPPED,
                                           f"Not compared, because the invoice is in {data.currency or 'an unknown currency'} "
                                           f"and {po.po_number} is in {po.currency}."))
    if not comparable:
        return result

    amounts = [net_line_amount(line, data, po.tax_rate_pct) for line in data.line_items]
    if amounts and all(amount is not None for amount in amounts):
        net_amount = sum(amounts, ZERO)
    elif data.tax_inclusive and data.total is not None:
        net_amount = money(data.total / (1 + po.tax_rate_pct / 100))
    else:
        net_amount = data.subtotal or ZERO

    bundled = match.coverage in ("bundled_full", "bundled_partial")
    if bundled:
        expected = sum((remaining_amount(item) for item in match.bundled_po_lines), ZERO)
        for code, label in (("FIN-005", "Unit prices against PO"), ("FIN-006", "Quantities against PO")):
            result.rules.append(RuleResult(code, label, STAGE, SKIPPED,
                                           "A single lump-sum line has no per-item prices or quantities to compare."))
    else:
        expected = ZERO
        for lm in match.line_matches:
            if lm.po_line is not None and lm.line.quantity is not None:
                expected += money(lm.line.quantity * lm.po_line.unit_price)
        result.rules += [_unit_prices(data, match.line_matches, po), _quantities(match.line_matches, po)]

    result.rules += [_balance(net_amount, po), _overall(net_amount, expected, po)]
    result.calculations = {"net_amount": _s(net_amount), "expected_amount": _s(expected),
                           "variance": _s(money(net_amount - expected)), "po_number": po.po_number}

    plan = AllocationPlan(po_id=po.id, amount=net_amount)
    if match.coverage == "bundled_full":
        plan.lines = [AllocationLine(item.id, remaining_quantity(item), remaining_amount(item))
                      for item in match.bundled_po_lines]
    else:
        for lm in match.line_matches:
            amount = net_line_amount(lm.line, data, po.tax_rate_pct)
            if lm.po_line is not None and lm.line.quantity is not None and amount is not None:
                plan.lines.append(AllocationLine(lm.po_line.id, lm.line.quantity, amount))
    result.allocation = plan
    return result
