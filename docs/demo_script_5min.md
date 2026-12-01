# Five-minute demo script

Recorded on the live link, https://invoiceai-6vhn.onrender.com, using the files in
`demo_video_kit/` (regenerate them with `python -m data_generation.generate_video_kit`).
Spoken words are in quotes, actions are in brackets. At a relaxed pace it runs about
4 minutes 40 seconds. Read it aloud twice first and change anything that doesn't sound like you.

## The files you upload

| File | What it is | Result |
|---|---|---|
| `Kestrel Foods.xlsx` | A new company: 4 suppliers (one blocked) and 4 purchase orders | Dataset created |
| `1_marigold_happy_path.pdf` | Every line matches the PO | Approved |
| `2_tarang_price_over_tolerance.pdf` | Reefer trips billed 6% above the PO price, tolerance 2% | Needs review |
| `3_sunvale_blocked_vendor.pdf` | The supplier is blocked after a failed food-safety audit | Rejected |
| `4_marigold_sent_again.pdf` | Byte-identical to file 1 under a new name | Rejected (duplicate) |
| `5_orbit_scanned.pdf` | Optional. An image-only scan, read through OCR. Takes about 15 s | Approved |

## Before you record

1. Open the live link. **Settings → Test AI connection** should say Gemini is available. If
   not, try again later, or use the fallback line at the end.
2. **Settings → Reset demo data**, then open the **Overview**.
3. Open the `demo_video_kit` folder in Finder, next to the browser, so you can drag files in.
4. Turn on Do Not Disturb, close other tabs, and set the browser zoom to about 110%.

---

## 0:00 to 0:25 · The problem

*[Overview page.]*

"Hi, I'm [your name], and this is InvoiceAI. Companies receive hundreds of supplier invoices a
month, and someone has to open each PDF, find the purchase order, check the numbers and decide
whether to pay. It's slow, and it's where expensive mistakes happen. InvoiceAI turns an invoice
PDF into a decision, and shows every step on the way."

## 0:25 to 1:05 · A new company's data

*[Click Upload. In step 1 click Upload a spreadsheet and drop `Kestrel Foods.xlsx`.]*

"Every company has its own suppliers and purchase orders, so we start with theirs. This is a
food company, Kestrel Foods. One Excel file, three sheets: suppliers, purchase orders and the
lines on each order. Every row is checked before anything is saved."

*[Point at the validation summary, then click Create dataset. Make sure step 1 shows Kestrel Foods.]*

"Four suppliers, one of them blocked, and four purchase orders. From now on, invoices are
checked against this company's data."

## 1:05 to 2:15 · The happy path, live

*[Drag `1_marigold_happy_path.pdf` into step 2.]*

"Here's an invoice from Marigold Packaging. Watch the pipeline."

*[Narrate as each step lights up.]*

"Step one reads the PDF. It has a text layer, so it skips OCR. Step two extracts the fields,
and this panel shows who is reading: Gemini 3.6 Flash, with a backup model and a local parser
standing by. Step three checks the data. Is the supplier real and allowed? Does every line match
the purchase order? Is it a duplicate? Do the totals add up? Step four decides."

*[Verdict appears.]*

"Approved. Every state you saw is a real event from the server, not an animation."

*[Click Open invoice. Hover over the Total field.]*

"And every value is found on the original page. That's how the system checks the AI instead of
trusting it."

## 2:15 to 3:20 · Edge cases

*[Upload. Drag files 2, 3 and 4 in together.]*

"Now three problems at once."

*[Point at each as it finishes.]*

"Tarang billed the truck trips at 44,520 against a PO price of 42,000. That's six percent over
a two percent tolerance, so it goes to a person. Sunvale is rejected outright: the company
blocked that supplier after a failed audit. And this last one is the Marigold invoice again
under a new filename. The bytes are identical, so it's rejected as a duplicate and can't be
paid twice."

## 3:20 to 3:55 · A person decides

*[Open the Tarang invoice. Review, then Approve. Tick the override, type "Rate increase agreed by
procurement", confirm.]*

"Here a person takes over. It shows the expected price, the actual price and the difference.
If procurement agreed the new rate, I can approve it, but only by declaring an override with a
reason, and that goes into an audit log that can't be quietly edited."

## 3:55 to 4:40 · How it's built

*[Open Settings.]*

"The design is one rule: Gemini reads, Python decides. The model only extracts fields. It never
sees the purchase orders and never makes the decision. Every money rule is plain Python with
exact decimals, so any decision can be explained and repeated. It runs on free tiers: the app on
Render, the database on Supabase, and the free Gemini tier with daily caps. Next I'd read
invoices straight from an email inbox and match them against goods receipts. Thanks for
watching."

---

## If you have spare time

Drop `5_orbit_scanned.pdf`: "This one is a scan, just an image. The app runs OCR first, then the
same checks." It takes about 15 seconds on the free server, so keep talking while it runs.

## If Gemini is overloaded while you record

In the happy path, replace the sentence about who is reading with:

"Google's free models are overloaded right now. You can see Gemini tried, the backup tried, and
the local parser took over, and it's labelled as the local parser. The rules don't change, so
the decision is just as safe."

## After recording

**Settings → Reset demo data**, so the reviewer starts with a clean dashboard.
