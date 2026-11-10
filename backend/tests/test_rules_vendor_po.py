
from app.extraction.schema import ExtractedInvoice, ExtractedLine, FieldEvidence
from app.models import PurchaseOrder
from app.rules.po_match import match_lines, match_purchase_order
from app.rules.vendor import verify_vendor
from sqlalchemy import select

ON_PAGE = {"vendor_name": FieldEvidence(status="verified"), "po_reference": FieldEvidence(status="verified")}
NOT_ON_PAGE = {"vendor_name": FieldEvidence(status="not_found"), "po_reference": FieldEvidence(status="not_found")}


def invoice(**values):
    return ExtractedInvoice(**values)


def outcomes(rules):
    return {rule.code: rule.outcome for rule in rules}


def test_vendor_verified_by_tax_id(session):
    match, rules = verify_vendor(session, invoice(vendor_name="Brightline Office Supplies Pvt. Ltd.",
                                                  vendor_tax_id="27DEMOA0001A1Z5"), ON_PAGE)
    assert match.vendor.id == "VEN-001" and match.verified and match.tax_id_confirmed
    assert outcomes(rules) == {"VEN-001": "pass", "VEN-002": "pass"}


def test_exact_name_without_tax_id_passes_with_a_note(session):
    match, rules = verify_vendor(session, invoice(vendor_name="BRIGHTLINE OFFICE SUPPLIES PRIVATE LIMITED"), ON_PAGE)
    assert match.vendor.id == "VEN-001" and not match.tax_id_confirmed
    assert outcomes(rules)["VEN-001"] == "info"


def test_similar_name_never_verifies_a_vendor(session):
    match, rules = verify_vendor(session, invoice(vendor_name="Brightline Office Supply Pvt. Ltd.",
                                                  vendor_tax_id="27DEMOX9931X1Z2"), ON_PAGE)
    assert match.vendor is None and not match.verified
    assert match.suggestion.id == "VEN-001"
    assert outcomes(rules)["VEN-001"] == "review"


def test_similar_name_without_tax_id_is_still_not_verified(session):
    match, rules = verify_vendor(session, invoice(vendor_name="Brightline Office Supply"), ON_PAGE)
    assert match.vendor is None
    assert outcomes(rules)["VEN-001"] == "review"


def test_known_name_with_wrong_tax_id_is_flagged_as_impersonation_risk(session):
    match, rules = verify_vendor(session, invoice(vendor_name="Brightline Office Supplies Pvt. Ltd.",
                                                  vendor_tax_id="27DEMOZ0000Z1Z0"), ON_PAGE)
    assert match.vendor is None and match.method == "name_tax_id_conflict"
    assert "not the one on file" in rules[0].message


def test_tax_id_of_one_vendor_with_the_name_of_another_is_flagged(session):
    match, rules = verify_vendor(session, invoice(vendor_name="Helix Packaging Industries",
                                                  vendor_tax_id="27DEMOA0001A1Z5"), ON_PAGE)
    assert match.vendor is None and match.method == "tax_id_name_conflict"
    assert outcomes(rules)["VEN-001"] == "review"


def test_unknown_vendor_goes_to_review(session):
    match, rules = verify_vendor(session, invoice(vendor_name="Totally Unrelated Trading"), ON_PAGE)
    assert match.vendor is None
    assert outcomes(rules)["VEN-001"] == "review"


def test_pending_vendor_needs_review(session):
    _, rules = verify_vendor(session, invoice(vendor_name="Redwood Catering Services",
                                              vendor_tax_id="29DEMOA0009A1Z1"), ON_PAGE)
    assert outcomes(rules)["VEN-002"] == "review"


def test_blocked_vendor_confirmed_by_tax_id_is_rejected(session):
    _, rules = verify_vendor(session, invoice(vendor_name="Orchid General Trading Co.",
                                              vendor_tax_id="27DEMOA0010A1Z8"), NOT_ON_PAGE)
    assert outcomes(rules)["VEN-002"] == "reject"


def test_blocked_vendor_on_uncertain_identity_is_reviewed_not_rejected(session):
    """A value the page does not support must never cause an automatic rejection."""
    _, rules = verify_vendor(session, invoice(vendor_name="Orchid General Trading Co."), NOT_ON_PAGE)
    assert outcomes(rules)["VEN-002"] == "review"


def test_fuzzy_match_to_blocked_vendor_is_reviewed_not_rejected(session):
    _, rules = verify_vendor(session, invoice(vendor_name="Orchid General Traders Co."), ON_PAGE)
    assert "reject" not in outcomes(rules).values()


def vendor_and_po(session, number):
    po = session.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == number))
    return po.vendor, po


def line(no=1, **values):
    return ExtractedLine(line_no=no, **values)


def test_po_reference_matches_despite_formatting(session):
    vendor, _ = vendor_and_po(session, "PO-2026-0201")
    data = invoice(po_reference="PO 2026/0201", currency="INR", line_items=[line(sku="BL-PAP-A4")])
    match, rules = match_purchase_order(session, data, vendor, ON_PAGE)
    assert match.method == "exact" and outcomes(rules)["PO-001"] == "pass"


def test_ocr_confusion_is_matched_but_flagged(session):
    vendor, _ = vendor_and_po(session, "PO-2026-0201")
    data = invoice(po_reference="PO-2O26-O2O1", currency="INR", line_items=[line(sku="BL-PAP-A4")])
    match, rules = match_purchase_order(session, data, vendor, ON_PAGE)
    assert match.po.po_number == "PO-2026-0201" and match.method == "ocr_folded"
    assert outcomes(rules)["PO-001"] == "review"


def test_ocr_folding_cannot_reach_another_vendors_po(session):
    vendor, _ = vendor_and_po(session, "PO-2026-0202")
    data = invoice(po_reference="PO-2O26-O2O1", currency="INR")
    match, _ = match_purchase_order(session, data, vendor, ON_PAGE)
    assert match.po is None


def test_po_of_another_vendor_is_flagged(session):
    vendor, _ = vendor_and_po(session, "PO-2026-0202")
    data = invoice(po_reference="PO-2026-0201", currency="INR", line_items=[line(sku="BL-PAP-A4")])
    _, rules = match_purchase_order(session, data, vendor, ON_PAGE)
    assert outcomes(rules)["PO-002"] == "review"


def test_implied_po_is_a_suggestion_that_needs_review(session):
    vendor, po = vendor_and_po(session, "PO-2026-0110")
    data = invoice(currency="INR", line_items=[line(i + 1, sku=item.sku, description=item.description)
                                               for i, item in enumerate(po.line_items)])
    match, rules = match_purchase_order(session, data, vendor, ON_PAGE)
    assert match.po.po_number == "PO-2026-0110" and match.method == "implied"
    assert outcomes(rules)["PO-001"] == "review"


def test_no_implied_po_when_two_could_fit(session):
    """PO-2026-0101 and PO-2026-0201 both sell A4 paper, so neither may be assumed."""
    vendor, _ = vendor_and_po(session, "PO-2026-0201")
    data = invoice(currency="INR", line_items=[line(sku="BL-PAP-A4", description="A4 copier paper")])
    match, rules = match_purchase_order(session, data, vendor, ON_PAGE)
    assert match.po is None and match.method == "missing"
    assert outcomes(rules)["PO-001"] == "review"


def test_unknown_po_reference(session):
    vendor, _ = vendor_and_po(session, "PO-2026-0201")
    match, rules = match_purchase_order(session, invoice(po_reference="PO-9999-0001"), vendor, ON_PAGE)
    assert match.method == "not_found" and "does not exist" in rules[0].message


def test_cancelled_po_rejects_only_on_a_certain_reference(session):
    vendor, _ = vendor_and_po(session, "PO-2026-0113")
    data = invoice(po_reference="PO-2026-0113", currency="INR")
    _, certain = match_purchase_order(session, data, vendor, ON_PAGE)
    _, uncertain = match_purchase_order(session, data, vendor, NOT_ON_PAGE)
    assert outcomes(certain)["PO-003"] == "reject"
    assert outcomes(uncertain)["PO-003"] == "review"


def test_line_matching_prefers_sku_and_uses_each_po_line_once(session):
    _, po = vendor_and_po(session, "PO-2026-0201")
    lines = [line(1, sku="BL-TON-26A", description="something else entirely"),
             line(2, description="A4 copier paper 75 GSM, ream of 500"),
             line(3, description="A4 copier paper 75 GSM, ream of 500")]
    results = match_lines(lines, po.line_items)
    assert results[0].po_line.sku == "BL-TON-26A" and results[0].method == "sku"
    assert results[1].po_line.sku == "BL-PAP-A4"
    assert results[2].status == "unmatched"
