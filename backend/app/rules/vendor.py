"""Vendor verification.

Identity is established by tax ID first, then exact normalised name. A similar name
is only ever a lead for a person to follow: it never verifies a vendor, because a
lookalike name with new bank details is a classic payment fraud.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..extraction.normalize import normalize_identifier, normalize_vendor_name
from ..extraction.schema import ExtractedInvoice, FieldEvidence
from ..models import Vendor
from .types import PASS, INFO, REJECT, REVIEW, SKIPPED, RuleResult

STAGE = "vendor_verification"
SAME_NAME_THRESHOLD = 85
CANDIDATE_THRESHOLD = 80
AMBIGUITY_MARGIN = 3


@dataclass
class VendorMatch:
    vendor: Vendor | None = None
    method: str = "none"
    # strong: tax ID and name agree, or exact name with no tax ID to contradict it.
    verified: bool = False
    tax_id_confirmed: bool = False
    suggestion: Vendor | None = None
    score: int = 0
    candidates: list[dict] = field(default_factory=list)


def _similarity(a: str, b: str) -> int:
    return round(fuzz.token_sort_ratio(a, b))


def match_vendor(vendors: list[Vendor], data: ExtractedInvoice) -> VendorMatch:
    name = normalize_vendor_name(data.vendor_name)
    tax_id = normalize_identifier(data.vendor_tax_id)

    scored = sorted(
        ((_similarity(name, v.name_normalized), v) for v in vendors),
        key=lambda pair: pair[0], reverse=True,
    ) if name else []
    candidates = [
        {"vendor_id": v.id, "code": v.code, "name": v.name, "score": score}
        for score, v in scored[:3] if score >= CANDIDATE_THRESHOLD
    ]

    by_tax_id = next((v for v in vendors if tax_id and normalize_identifier(v.tax_id) == tax_id), None)
    if by_tax_id is not None:
        similarity = _similarity(name, by_tax_id.name_normalized) if name else 100
        if similarity >= SAME_NAME_THRESHOLD:
            return VendorMatch(by_tax_id, "tax_id", True, True, score=similarity, candidates=candidates)
        return VendorMatch(None, "tax_id_name_conflict", False, False, by_tax_id, similarity, candidates)

    exact = next((v for v in vendors if name and v.name_normalized == name), None)
    if exact is not None:
        if tax_id:
            return VendorMatch(None, "name_tax_id_conflict", False, False, exact, 100, candidates)
        return VendorMatch(exact, "exact_name", True, False, score=100, candidates=candidates)

    if candidates:
        best = next(v for v in vendors if v.id == candidates[0]["vendor_id"])
        close = [c for c in candidates if candidates[0]["score"] - c["score"] <= AMBIGUITY_MARGIN]
        method = "ambiguous" if len(close) > 1 else "fuzzy"
        return VendorMatch(None, method, False, False, best, candidates[0]["score"], candidates)
    return VendorMatch(method="none")


def verify_vendor(
    session: Session, data: ExtractedInvoice, evidence: dict[str, FieldEvidence], dataset_id: int | None = None,
) -> tuple[VendorMatch, list[RuleResult]]:
    """Only the vendor master of the invoice's own dataset is searched."""
    query = select(Vendor)
    if dataset_id is not None:
        query = query.where(Vendor.dataset_id == dataset_id)
    vendors = list(session.scalars(query))
    match = match_vendor(vendors, data)
    return match, [_identity_rule(match, data), _status_rule(match, evidence)]


def _identity_rule(match: VendorMatch, data: ExtractedInvoice) -> RuleResult:
    code, name = "VEN-001", "Vendor identity"
    evidence = {
        "invoice_vendor": data.vendor_name,
        "invoice_tax_id": data.vendor_tax_id,
        "method": match.method,
        "similarity": match.score,
        "candidates": match.candidates,
    }
    printed = data.vendor_name or "The vendor"
    if match.method == "tax_id":
        return RuleResult(code, name, STAGE, PASS,
                          f"{match.vendor.name} verified by tax ID {match.vendor.tax_id}, and the name agrees.",
                          evidence)
    if match.method == "exact_name":
        return RuleResult(code, name, STAGE, INFO,
                          f"{match.vendor.name} matched on exact name. The invoice shows no tax ID to confirm it.",
                          evidence)
    if match.method == "tax_id_name_conflict":
        return RuleResult(code, name, STAGE, REVIEW,
                          f"Tax ID {data.vendor_tax_id} belongs to {match.suggestion.name}, but the invoice "
                          f"is from \"{printed}\". The two do not agree.", evidence)
    if match.method == "name_tax_id_conflict":
        return RuleResult(code, name, STAGE, REVIEW,
                          f"The name matches {match.suggestion.name}, but tax ID {data.vendor_tax_id} is not the "
                          f"one on file ({match.suggestion.tax_id}). This can indicate an impersonated vendor.",
                          evidence)
    if match.method == "fuzzy":
        return RuleResult(code, name, STAGE, REVIEW,
                          f"\"{printed}\" is not in the vendor master. It resembles {match.suggestion.name} "
                          f"({match.score}% similar), but a similar name is not proof of identity.", evidence)
    if match.method == "ambiguous":
        names = " and ".join(c["name"] for c in match.candidates[:2])
        return RuleResult(code, name, STAGE, REVIEW,
                          f"\"{printed}\" could be {names}. A person must decide which, if either.", evidence)
    if data.vendor_name or data.vendor_tax_id:
        return RuleResult(code, name, STAGE, REVIEW,
                          f"\"{printed}\" is not in the vendor master and resembles no approved vendor.", evidence)
    return RuleResult(code, name, STAGE, REVIEW, "No vendor name or tax ID could be read.", evidence)


def _status_rule(match: VendorMatch, evidence: dict[str, FieldEvidence]) -> RuleResult:
    code, name = "VEN-002", "Vendor approval status"
    vendor = match.vendor
    if vendor is None:
        if match.suggestion is not None and match.suggestion.status != "approved":
            return RuleResult(code, name, STAGE, REVIEW,
                              f"The closest vendor, {match.suggestion.name}, is {match.suggestion.status}.",
                              {"suggested_vendor": match.suggestion.id, "status": match.suggestion.status})
        return RuleResult(code, name, STAGE, SKIPPED, "Not checked, because the vendor is not verified.")
    details = {"vendor_id": vendor.id, "status": vendor.status, "reason": vendor.status_reason}
    if vendor.status == "approved":
        return RuleResult(code, name, STAGE, PASS, f"{vendor.name} is an approved vendor.", details)
    if vendor.status == "pending":
        return RuleResult(code, name, STAGE, REVIEW,
                          f"{vendor.name} is still pending onboarding. {vendor.status_reason or ''}".strip(), details)
    # Rejection needs certainty: the identity must be confirmed by tax ID, or by an exact
    # name that was really found on the page.
    name_on_page = evidence.get("vendor_name", FieldEvidence(status="missing")).status == "verified"
    if match.tax_id_confirmed or name_on_page:
        return RuleResult(code, name, STAGE, REJECT,
                          f"{vendor.name} is blocked. {vendor.status_reason or ''}".strip(), details)
    return RuleResult(code, name, STAGE, REVIEW,
                      f"This appears to be blocked vendor {vendor.name}, but the identity is not certain "
                      "enough to reject automatically.", details)
