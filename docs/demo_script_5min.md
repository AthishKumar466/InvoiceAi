# Five-minute demo script

Spoken words are in quotes. Actions are in brackets. Read it aloud once before recording: it
is written to be said, so change anything that does not sound like you.

**Before you record:** go to Settings, choose **Reset demo data**, then open the Overview.
See `demo_runbook.md` for the full checklist.

---

## 0:00 to 0:30 · The problem

*[On the Overview page.]*

"Hi, I'm [your name], and this is InvoiceAI. A mid-size company gets hundreds of vendor
invoices a month. Someone opens each PDF, finds the purchase order, checks the numbers and
decides what to do. It's slow, and it's exactly where a tired person on a Friday makes an
expensive mistake. InvoiceAI takes an invoice PDF and produces a reasoned decision, with
everything in between visible."

## 0:30 to 1:20 · The application

*[Point at the KPI cards, then the trend chart.]*

"This dashboard is calculated from the database. These twenty invoices are seeded history,
but they ran through the real pipeline, so you can see what was approved, what's waiting for
a person, and what was rejected."

*[Click Purchase orders, then open any PO with a part-filled bar.]*

"On the other side is the procurement system: approved vendors, purchase orders, and what
each PO has left. Each PO has a tolerance. Here it's two percent, which is a demo setting, not
a standard. The invoices were generated from these same POs, so the test data is consistent."

## 1:20 to 2:20 · The happy path

*[Click Upload. Drag in `01_happy_path_brightline.pdf`. Click Process invoice.]*

"Let's process one. This is a clean invoice from Brightline."

*[The stages run. Narrate as they appear.]*

"This is the live run view. Every row is a real backend event, stored as it happens, so a
refresh loses nothing. It validates the file and reads the text. OCR is skipped, because this
PDF has a text layer. Then the fields are extracted, and the vendor is verified by tax ID.
The PO is matched line by line, it checks for duplicates, and then Python recalculates
everything: the lines, the tax, the total, and the balance left on the PO."

*[The verdict appears. Click Open invoice, then hover over Total.]*

"Approved for payment processing. And here's the part I like most. Every field is located on
the original document. That's how the system checks an extraction without trusting anyone's
confidence score."

## 2:20 to 3:30 · The edge cases

*[Click Upload. In Sample invoices, click Run on Duplicate with a new filename.]*

"Now the harder cases. Someone resubmits that invoice under a new filename. The bytes are
identical, so it's a confirmed duplicate. It's rejected and it takes nothing from the PO. That
is one of very few things the system will reject by itself."

*[Click Upload, then Run on Price above tolerance. Watch stage 8 turn amber.]*

"This one looks fine at first. It's the right vendor and the right PO. But watch the financial
stage."

*[Click Review invoice. The PO comparison tab is already open.]*

"It needs review. The laptop price is six and a half percent above the PO, against a two
percent tolerance. It doesn't just say 'mismatch'. It shows the expected price, the actual
price, the variance and the reason. Anything uncertain comes here, like a blurred scan or a
lookalike vendor. It never guesses."

## 3:30 to 4:15 · Human review and audit

*[Click Approve. Enter your name. Tick the override. Type a reason. Click Approve.]*

"So a person takes over. Say procurement agreed this price. I can approve it, but because
checks are still flagged, I have to declare an override and give a reason. Only now does it
consume the PO."

*[Open the History tab.]*

"It's all in an append-only audit trail: who did what, and when. If I'd corrected a value
instead, the rules would run again, and it still wouldn't approve itself. And some things
can't be overridden at all, like billing more than a PO allows."

## 4:15 to 5:00 · How it's built

*[Open Settings.]*

"The design comes down to one line: Gemini reads, Python decides. The model only extracts
fields. It never sees the POs and it never makes a decision. Every financial rule is plain
Python with exact decimals, so a decision can always be explained and repeated. It costs
nothing to run: the free tier is pinned in code, results are cached, and there's a labelled
local parser if the API is down."

"The main limits are that it takes uploads rather than reading an inbox, and it matches to POs
but not goods receipts. Those are what I'd build next. Thanks for watching."

---

## If Gemini is not configured when you record

Replace the sentence about extraction in the happy path with:

"Fields are read here by the local parser, and the app labels that honestly. With a Gemini key,
this same step uses the model."
