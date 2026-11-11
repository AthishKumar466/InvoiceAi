# Business rules

Every rule below runs on every invoice. Each one records its result, a plain-language
message, its evidence and any calculation. Rules return one of five results.

| Result | Meaning | Effect |
|---|---|---|
| `pass` | Satisfied | None |
| `info` | Satisfied, with something worth noting | None |
| `review` | Uncertain or out of bounds | Sends the invoice to a person |
| `reject` | A confirmed policy violation | Rejects the invoice |
| `skipped` | Not applicable or not possible | None |

## Whose data the rules use

Each invoice is checked against the procurement dataset recorded when it was uploaded: one
company's vendor master and purchase orders. The vendor rules search only that company's
vendors, the PO rules only its purchase orders, and the duplicate rules only its earlier
invoices. Another company's invoice is not a duplicate, and another company's PO with the
same number is not this one.

The same document can therefore get different decisions for different companies, which is
correct. With the sample client workbook, the demo happy-path invoice goes to review, because
that company negotiated a lower toner price, and the Helix invoice is rejected, because that
company has blocked Helix.

## How a decision is made

There is no score and no model. The worst rule result decides.

- Any `reject` gives **REJECTED**.
- Otherwise, any `review` gives **NEEDS_REVIEW**.
- Otherwise, **APPROVED**, which means approved for payment processing. No payment is made.

A rejection needs certainty. Something a model read, but the page does not support, can
never cause one. For example, a blocked vendor is only rejected if it is confirmed by tax ID
or an exact name found on the page. Otherwise the invoice goes to a person.

## Extraction

| Code | Rule | Passes when | Otherwise |
|---|---|---|---|
| EXT-001 | Required fields present | Vendor, invoice number, date, currency and total were read | Review |
| EXT-002 | Values traceable to the page | Every key value was located on the page | Review |
| EXT-003 | Line items read | At least one line item was read | Review |
| EXT-004 | Readings marked uncertain | The extractor flagged nothing that affects money or matching | Review. An ambiguous date is only noted. |

**Corroboration (EXT-002).** Tesseract gives long codes low confidence whether or not it read
them correctly, so a low score alone proves little. A low-confidence value is accepted only
if something independent confirms it:

- A tax ID or PO number that exactly matches master data.
- A total or subtotal that the invoice's own arithmetic reconciles.

An invoice number has nothing to confirm it, so a low-confidence reading goes to a person.

## Vendor verification

| Code | Rule | Passes when | Otherwise |
|---|---|---|---|
| VEN-001 | Vendor identity | The tax ID matches and the name agrees at 85% or more, or the exact name matches and no tax ID is printed (a note) | Review |
| VEN-002 | Vendor approval status | The vendor is approved | `pending`: review. `blocked`: reject if identity is certain, otherwise review. |

A similar name never verifies a vendor. A lookalike name with new bank details is a classic
payment fraud, so a fuzzy match is only offered to a reviewer as a suggestion.

| Situation | Result |
|---|---|
| Tax ID and name both match | Verified |
| Exact name, no tax ID on the invoice | Verified, with a note |
| Known name, but a tax ID that is not on file | Review: possible impersonation |
| One vendor's tax ID with another's name | Review |
| Name is 80% or more similar, not exact | Review, with the candidate named |
| Two candidates within 3 points of each other | Review, as ambiguous |

## Purchase order matching

| Code | Rule | Passes when | Otherwise |
|---|---|---|---|
| PO-001 | PO reference | It matches a PO exactly, ignoring punctuation and case | Review |
| PO-002 | PO belongs to vendor | The PO was raised for this vendor | Review |
| PO-003 | PO approval status | The PO is approved | Cancelled: reject if the link is certain, otherwise review. Pending or closed: review. |
| PO-004 | PO validity | The invoice date falls within the PO's dates | Review |
| PO-005 | Currency | The invoice, PO and vendor permissions agree | Review |
| PO-006 | Line item matching | Every line matches a PO line | Review |

- **Lines** match on SKU first, then on description. 85% or more is a match, 65 to 84% is
  flagged as unclear, and below that the line is not on the PO. Each PO line is used once.
- **OCR confusions** such as O for 0 are tolerated only among the vendor's own POs, and such a
  match is always flagged.
- **Implied PO.** With no usable reference, one open PO from the vendor that fits every line
  is suggested. It always needs confirming, and any tie means no suggestion.
- **Bundled invoices.** One lump-sum line that ties to everything left on the PO is accepted
  with a note, because the whole remaining value is already authorised. If it only equals
  some of the lines, it goes to a person, because it cannot show what was delivered.

## Duplicate detection

| Code | Signal | Class | Result |
|---|---|---|---|
| DUP-001 | Identical SHA-256 | Confirmed | Reject |
| DUP-002 | Identical normalised text in a different file | Confirmed | Reject |
| DUP-003 | Same vendor, number, date and amount, all read reliably | Confirmed | Reject |
| DUP-003 | Same vendor and number, but a different date or amount | Possible | Review |
| DUP-004 | Same vendor and amount within 3 days, different number | Possible | Review |
| DUP-005 | 97% identical text, same amount, within 14 days | Possible | Review |
| DUP-006 | Same vendor and PO, different number and amount | Similar but legitimate | Note |

Similar text means little by itself, because one vendor's invoices share a template. That is
why DUP-005 also needs a matching amount and a nearby date. Without those conditions,
legitimate split and recurring invoices would be flagged. An early version did exactly that,
and a regression test now guards against it.

## Financial validation

| Code | Rule | Passes when | Otherwise |
|---|---|---|---|
| FIN-001 | Line arithmetic | Quantity times unit price equals the line amount, within 0.05 | Review |
| FIN-002 | Lines add up | Line amounts add up to the subtotal | Review |
| FIN-003 | Tax | Tax matches the PO's rate, within 0.05 | Review |
| FIN-004 | Invoice total | Subtotal plus tax equals the total | Review |
| FIN-005 | Unit prices against PO | Each price is within tolerance | Review |
| FIN-006 | Quantities against PO | Each quantity fits what remains | Review |
| FIN-007 | PO balance | The value fits the remaining balance | Review |
| FIN-008 | Overall variance | Total variance is within tolerance | Review |
| FIN-009 | PO balance at approval | Another invoice did not take the balance first | Review |

Two different questions are being asked. Does the invoice agree with itself? Does it agree
with the PO? The tolerance applies only to the second. An invoice whose own sums are wrong is
not close enough, it is wrong.

### Tolerance

The default of 2% is a demonstration setting, not an industry standard. Each PO stores its
own value, and it includes the boundary: exactly 2.00% passes and 2.01% does not.

For each comparison the system records the expected amount, the actual amount, and the
absolute and percentage variance.

```
expected  = invoice quantities at PO unit prices
variance  = invoiced net value - expected
variance% = variance / expected x 100
```

### Tax

PO values are always before tax. A tax-inclusive invoice is converted to net before it is
compared, so like is compared with like.

```
net = gross / (1 + rate / 100)
```

### Split purchase orders

A PO may be invoiced many times. An approved invoice consumes value and quantity from the PO,
recorded in the `po_allocations` ledger. The ceiling is the ordered amount plus tolerance.

Invoices in review consume nothing until a person approves them. Rejected invoices never
consume anything. Reprocessing an approved invoice first returns what it consumed, so a PO
cannot be charged twice.

## Human review

| Action | Rule |
|---|---|
| Correct data | Allowed only while awaiting review. Each change records the old value, new value, who and when. |
| After a correction | The rules run again. The invoice stays in review even if everything now passes. |
| Approve with checks still flagged | Needs an explicit override and a written reason, and is recorded as an override. |
| Reject | Needs a written reason. |

**What cannot be overridden:**

- A confirmed duplicate, a blocked vendor or a cancelled PO.
- More value or quantity than the PO allows. The PO would have to be amended.
- Approving with no PO identified.
- Charging a PO in a different currency.

## Evidence score

A rule-based summary for people, from 0 to 100. It is **not a probability**, and no decision
depends on the score itself. It starts at 100 and loses points as follows.

| Finding | Points |
|---|---|
| A critical field is missing or not on the page | 25 each |
| A critical field has low OCR confidence | 10 each |
| An important field is not on the page | 15 each |
| An important field is missing | 8 each |
| An important field has low OCR confidence | 5 each |
| No line items | 15 |
| A line has no amount | 8 |
| Lines do not add up to the subtotal | 15 |
| Subtotal and tax do not add up to the total | 15 |
| Read by OCR | 2 |

Critical fields are vendor name, invoice number, invoice date and total. Important fields are
PO reference, currency, subtotal and vendor tax ID.
