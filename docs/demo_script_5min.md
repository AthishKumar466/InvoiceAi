# Five-minute demo script

Spoken words are in quotes. Actions are in brackets. Read it aloud once before recording: it
is written to be said, so change anything that does not sound like you.

**Before you record:** go to Settings, choose **Reset demo data**, then open the Overview.
See `demo_runbook.md` for the full checklist.

---

## 0:00 to 0:25 · The problem

*[On the Overview page.]*

"Hi, I'm [your name], and this is InvoiceAI. A mid-size company gets hundreds of vendor
invoices a month. Someone opens each PDF, finds the purchase order, checks the numbers and
decides what to do. It's slow, and it's exactly where a tired person on a Friday makes an
expensive mistake. InvoiceAI takes an invoice PDF and produces a reasoned decision, with
everything in between visible."

## 0:25 to 1:00 · The application

*[Point at the KPI cards, then at "Checking against Demo company" in the header.]*

"This dashboard is calculated from the database. These twenty invoices are seeded history,
but they ran through the real pipeline. Up here is whose procurement data we're checking
against: right now, a demo company with ten vendors and twenty purchase orders. Each PO has a
two percent tolerance, which is a demo setting, not a standard."

## 1:00 to 2:00 · The happy path

*[Click Upload. Point at step 1, then drag `01_happy_path_brightline.pdf` into step 2 and
click Process invoice.]*

"Step one is the procurement data, step two the invoice. This is a clean one from Brightline."

*[The pipeline runs. Narrate as each step lights up.]*

"This is the live pipeline, and every state is a real backend event, so a refresh loses
nothing. First it reads the document: OCR is skipped because there's a text layer. Then the
AI extracts the fields, and you can see exactly who's reading: Gemini 3.6 Flash, with a backup
model standing by, and a local parser behind that. Then Python checks the data against the
demo company's vendors and POs, and decides."

*[The verdict appears. Click Open invoice, then hover over Total.]*

"Approved for payment processing. And every field is located on the original document.
That's how the system checks an extraction without trusting anyone's confidence score."

## 2:00 to 2:50 · The edge cases

*[Click Upload. In Sample invoices, click Run on Duplicate with a new filename.]*

"Now the harder cases. Someone resubmits that invoice under a new filename. The bytes are
identical, so it's a confirmed duplicate, rejected, and it takes nothing from the PO."

*[Click Upload, then Run on Price above tolerance. Watch Financials turn amber.]*

"This one is the right vendor and the right PO, but the laptop is six and a half percent over
the PO price, against a two percent tolerance. It shows the expected price, the actual price
and the variance. Anything uncertain goes to a person. It never guesses."

## 2:50 to 3:35 · The client's own data

*[Click Upload. In step 1, click Upload a spreadsheet and drop `sample_client_procurement.xlsx`.]*

"A real client would bring their own vendor master and POs. This is one Excel workbook with
three sheets. Every row is checked before anything is saved: here, three vendors, two POs, six
lines, all valid."

*[Name it Sample client and click Create dataset. Then click Run on Happy path.]*

"Now I run the same happy-path invoice, but against this client. Same PDF, same vendor. This
time it goes to review: this client negotiated the toner at 3,900, and the invoice charges
4,250. The decision depends on whose data you check against, and the pipeline says which data
it used."

## 3:35 to 4:15 · Human review and audit

*[Click Review invoice. Click Approve. Tick the override. Type a reason. Click Approve.]*

"A person takes over. Say procurement agreed the new price. I can approve it, but because a
check is still flagged, I have to declare an override and give a reason. Only now does it
consume the PO, and it's all in an append-only audit trail: who did what, and when."

## 4:15 to 5:00 · How it's built

*[Open Settings.]*

"The design comes down to one line: Gemini reads, Python decides. The model only extracts
fields. It never sees the POs and it never makes a decision. Every financial rule is plain
Python with exact decimals, so a decision can always be explained and repeated. It costs
nothing to run: the free tier is pinned in code, results are cached, and if the main model is
overloaded a backup model takes over, with the local parser as the last resort."

"The main limits are that it takes uploads rather than reading an inbox, and it matches to POs
but not goods receipts. Those are what I'd build next. Thanks for watching."

---

## If Gemini is not configured when you record

Replace the sentence about extraction in the happy path with:

"Fields are read here by the local parser, and the app labels that honestly. With a Gemini key,
this same step uses the model."
