"""Turns rule results into one outcome. There is no model and no scoring here: the
worst rule outcome decides, so any decision can be traced to specific rules."""
from __future__ import annotations

from .types import INFO, REJECT, REVIEW, RuleResult

APPROVED, NEEDS_REVIEW, REJECTED = "APPROVED", "NEEDS_REVIEW", "REJECTED"


def outcome_of(rules: list[RuleResult]) -> str:
    if any(rule.outcome == REJECT for rule in rules):
        return REJECTED
    if any(rule.outcome == REVIEW for rule in rules):
        return NEEDS_REVIEW
    return APPROVED


def reasons_of(rules: list[RuleResult]) -> list[dict]:
    order = {REJECT: 0, REVIEW: 1, INFO: 2}
    selected = [rule for rule in rules if rule.outcome in order]
    selected.sort(key=lambda rule: order[rule.outcome])
    return [
        {"code": rule.code, "name": rule.name, "stage": rule.stage,
         "outcome": rule.outcome, "message": rule.message}
        for rule in selected
    ]


def summarize(outcome: str, rules: list[RuleResult], context: dict) -> str:
    executed = [rule for rule in rules if rule.outcome != "skipped"]
    label = context.get("invoice_label", "This invoice")
    vendor = context.get("vendor_name")
    po_number = context.get("po_number")

    if outcome == APPROVED:
        parts = f"{label}"
        if vendor:
            parts += f" from {vendor}"
        if po_number:
            parts += f" matches {po_number}"
        notes = sum(1 for rule in rules if rule.outcome == INFO)
        tail = f" with {notes} note{'s' if notes != 1 else ''}" if notes else ""
        return f"Approved for payment processing. {parts} and passed all {len(executed)} checks{tail}."

    blocking = [rule for rule in rules if rule.outcome == (REJECT if outcome == REJECTED else REVIEW)]
    lead = blocking[0].message
    others = len(blocking) - 1
    extra = f" {others} other issue{'s' if others != 1 else ''} also flagged." if others else ""
    if outcome == REJECTED:
        return f"Rejected. {lead}{extra}"
    return f"Needs review. {lead}{extra}"
