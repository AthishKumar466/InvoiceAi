# How InvoiceAI works, explained simply

This guide explains the whole app in plain language. Every technical or business word is
explained the first time it appears, in a box like this:

> **Word** — what it means.

Read it top to bottom once. Then use section 12 as your quick revision sheet before the interview.

---

## 1. The story in one paragraph

Companies buy things from other companies: paper, laptops, truck trips. After delivering, the
seller sends a bill. Someone in the buyer's accounts team has to open each bill, check it
against what the company actually ordered, and decide whether to pay. Doing that by hand for
hundreds of bills a month is slow, boring, and easy to get wrong. **InvoiceAI does that checking
automatically.** You give it a bill as a PDF. AI reads the bill, plain business rules check it,
and the app gives a decision: **Approved**, **Needs review** (a person must look), or
**Rejected**. It shows every step on the way, live.

---

## 2. The business words

> **Invoice** — the bill a seller sends after supplying goods or services. It lists what was
> supplied, how many, the price of each, the tax, and the total to pay.

> **Vendor** (also called **supplier**) — the company that sends the invoice and wants to be paid.

> **Buyer** — the company that receives the invoice and pays it. In the demo it is "Larkspur
> Retail"; in the video kit it is "Kestrel Foods".

> **Purchase order (PO)** — a document the buyer creates *before* buying. It says "we agree to
> buy these items, this many, at this price, from this vendor." It is the buyer's promise. An
> invoice should match a PO. Example number: `PO-2026-0201`.

> **PO line** — one row on a PO, for example "40 rolls of labels at ₹1,250 each".

> **Procurement** — the buying process of a company: choosing vendors, creating POs, receiving goods.

> **Vendor master** — the company's official list of approved vendors, with their names, tax IDs,
> and whether they are allowed (approved) or banned (blocked).

> **Accounts payable (AP)** — the team (or process) that pays the company's bills. InvoiceAI
> automates part of AP's work.

> **Tax ID / GSTIN** — a vendor's government registration number. In India it is the GSTIN, a
> 15-character code like `27DEMOK0101K1Z3`. Two companies can have similar names but never the
> same tax ID, so it is the safest way to identify a vendor. (All IDs in this project contain
> "DEMO", so they can never be mistaken for real ones.)

> **GST** — Goods and Services Tax, India's sales tax. Inside one state it is split into **CGST**
> (central) and **SGST** (state), half each. Between states it is one **IGST** (integrated).
> Example: 18% GST inside Maharashtra = 9% CGST + 9% SGST.

> **Tolerance** — how much difference is acceptable. The demo uses 2%: if the PO price is ₹100,
> an invoice price up to ₹102 is accepted. More than that goes to a person. 2% is a demo
> setting, not an official rule, and each PO can set its own.

> **Duplicate invoice** — the same bill sent twice. Paying it twice is a common and costly mistake.

> **Over-billing** — billing more than was ordered, for example 15 more wrenches on a PO whose
> wrenches have all been billed already.

> **Override** — when a person approves something the rules flagged, on purpose, and writes down why.

> **Audit trail / audit log** — a permanent record of who did what and when. Auditors (people
> who check a company's finances) rely on it.

> **Synthetic data** — made-up data that looks real. Every invoice, vendor and PO in this
> project is invented. Nothing belongs to a real company.

---

## 3. The big picture: the parts of the app

Think of a restaurant. The **frontend** is the dining room you see. The **backend** is the
kitchen where the work happens. The **database** is the store room. **Gemini** is a specialist
chef you call for one job only.

```
 You (browser)  ──►  Frontend (the screens)  ──►  Backend (the brain)  ──►  Database (memory)
                                                     │
                                                     └──►  Gemini AI (only reads the invoice)
```

### The frontend: what you see

> **Frontend** — the part of an app that runs in your web browser: pages, buttons, charts.

> **React** — a popular JavaScript library for building interactive web pages out of reusable
> pieces called *components* (a button, a card, a table).

> **TypeScript** — JavaScript with *types*: you declare that a value is a number or text, and
> mistakes are caught before the code runs.

> **Vite** — the tool that bundles the frontend code into files a browser can load quickly.

> **Tailwind CSS** — a way to style pages (colours, spacing, fonts) using short class names.

Main screens: **Overview** (dashboard with totals and charts), **Upload**, **Run** (the live
pipeline view), **Inbox** (all invoices, with search and filters), **Exceptions** (problems to
fix), **Vendors**, **Purchase orders**, **Procurement data**, **Audit**, **Analytics**, **Settings**.

### The backend: where the work happens

> **Backend** — the program on the server that does the real work and stores data. Users never
> see it directly.

> **Server** — a computer on the internet that runs the backend and answers requests.

> **Python** — the programming language the backend is written in.

> **FastAPI** — a Python framework (ready-made foundation) for building APIs quickly.

> **API (Application Programming Interface)** — a set of addresses the frontend can call to ask
> the backend for something. Example: `POST /api/invoices/upload` means "here is a PDF, please
> process it".

> **Endpoint** — one of those addresses.

> **JSON** — a simple text format for sending data, like `{"total": "184906.00", "status": "APPROVED"}`.

### The database: the memory

> **Database** — an organised store of data in tables (like spreadsheets that are linked to
> each other). It keeps invoices, vendors, POs, decisions and the audit log.

> **SQL** — the language used to ask a database questions.

> **PostgreSQL** — a powerful, free database. The live app uses it.

> **SQLite** — a small database stored in one file. Used when running the app on a laptop.

> **SQLAlchemy / ORM** — an ORM (Object-Relational Mapper) lets Python code work with database
> rows as normal Python objects, so we write Python instead of raw SQL.

> **Table** — one kind of record. Main tables here: invoices, vendors, purchase orders, PO lines,
> processing runs, events, audit log, procurement datasets, stored documents.

### The AI

> **AI model / LLM (Large Language Model)** — a program trained on huge amounts of text that
> can read and write language. It can read an invoice and say "the total is ₹1,84,906".

> **Gemini** — Google's family of AI models. We use **Gemini 3.6 Flash** as the main reader
> and **Gemini 3.5 Flash** as the backup. "Flash" models are the fast, cheap ones.

> **Free tier** — the free usage level of a service, with limits on how much you can use.

---

## 4. The most important idea: "Gemini reads, Python decides"

This is the one sentence to remember.

- **Gemini's only job is reading.** It turns the invoice into neat fields: vendor name, invoice
  number, dates, lines, totals. It never sees the purchase orders and never makes the decision.
- **Python rules make the decision.** Every check is ordinary code written by us, with exact maths.

**Why?** AI can make mistakes, and it can't fully explain itself. A finance decision must be
**explainable** (you can say exactly why) and **repeatable** (same input, same answer every
time). Plain rules give both. The AI does the part it's best at (reading messy documents), and
the rules do the part that must be exact (judging).

---

## 5. The pipeline, step by step

> **Pipeline** — a series of steps, where each step's output feeds the next, like an assembly line.

> **Stage** — one step of the pipeline.

The app shows **4 phases** containing **9 stages**:

```
1. READ THE DOCUMENT      2. EXTRACT THE FIELDS     3. CHECK THE DATA          4. DECIDE
   File check                Who is reading:          Vendor                     Decision
   Text layer                Gemini 3.6 Flash         Purchase order
   OCR (if scanned)          → Gemini 3.5 Flash       Duplicates
                             → Local parser           Financials
```

### Phase 1 — Read the document

**Stage 1: File check.** Is this really a PDF? Is it under 10 MB and 20 pages? Is it broken?
A bad file fails here, clearly, instead of causing a mysterious error later.

> **PDF** — a file format that looks the same on every device. Most invoices are PDFs.

**Stage 2: Text layer.** The app tries to pull the text straight out of the PDF.

> **Text layer** — real, selectable letters inside a PDF. A PDF made by billing software has
> one; you can copy text from it.

> **PyMuPDF** — the Python library we use to open PDFs and read their text and word positions.

It also records **where on the page** each word sits. That matters later (see "evidence score").

**Stage 3: OCR, only if needed.** If there is no text layer, the PDF is just a picture, usually
a scan of paper.

> **Scan** — a photo of a paper page, saved as a PDF. To a computer it is only pixels, not letters.

> **OCR (Optical Character Recognition)** — software that looks at an image and recognises the
> shapes as letters and numbers, turning a picture back into text.

> **Tesseract** — the free, open-source OCR engine we use.

> **DPI (dots per inch)** — how detailed an image is. We turn the page into a 200 DPI image
> before OCR: detailed enough to read, small enough to be fast.

> **Confidence** — Tesseract's own score of how sure it is about each word. The app shows the
> average, for example "94.8% mean confidence".

Before OCR the app also **straightens** the page (a scan is often tilted slightly) and boosts
the contrast.

### Phase 2 — Extract the fields

> **Extraction** — pulling specific pieces of information out of a document: vendor name,
> invoice number, invoice date, due date, PO number, each line (description, quantity, unit
> price, amount), subtotal, tax and total.

**Who reads, in order:**

1. **Gemini 3.6 Flash (main).** The app sends the document text with instructions and a
   **schema**, and Gemini returns the fields as JSON.

   > **Schema** — a strict template for the answer: which fields, and what type each one is. If
   > Gemini's answer doesn't fit the template, it's rejected as malformed.

   > **Prompt / system instruction** — the written instructions we give the AI, for example
   > "Extract this invoice. Copy values exactly as printed."

2. **Gemini 3.5 Flash (backup).** If the main model is overloaded, too slow, or out of quota,
   the backup gets **one** try.

3. **Local parser (last resort).** If both fail, our own code reads the fields.

   > **Local parser** — code written by us that finds fields using patterns, for example "the
   > number after the words *Invoice No.*". It runs on our server, costs nothing, and needs no
   > internet. It's less flexible than AI but always available.

   > **Fallback** — a backup plan that takes over when the main plan fails.

The screen always says **who actually read the invoice**. The app never pretends the AI read it
when it didn't.

**Limits that keep it free:**

> **Rate limit** — a cap on how often something may happen. We allow at most **30 Gemini calls a
> day** and **5 a minute**. If a minute is full, the request waits in a **queue** (a waiting line)
> for a free slot. A document never uses more than 2 AI calls.

> **Cache** — a saved copy of a previous answer. If the exact same file comes again, the saved
> fields are reused instead of asking Gemini again.

> **Quota** — the amount of usage a service allows you (Google's limit).

> **HTTP 503** — the error code a server sends when it's overloaded ("service unavailable"). On
> busy evenings Gemini returned this, and the fallback took over automatically.

**Checking the AI's work: the evidence score.** After extraction, the app looks for every
extracted value **on the actual page**. If Gemini says the total is 1,84,906.00, the app finds
"1,84,906.00" in the document's words and remembers where it is.

> **Grounding** — checking that each answer really appears in the source document.

> **Evidence score** — 0 to 100: how many important values were found on the page. 100 means
> everything was found. A value that can't be found is suspicious, because the AI may have
> *hallucinated* it.

> **Hallucination** — when an AI confidently states something that isn't true or isn't there.

That's why you can hover over a field on the invoice page and see it highlighted on the
document. It's also how the app catches AI mistakes without trusting the AI's own confidence.

The app also checks that the extracted numbers **reconcile**: quantity × price = line amount,
lines add up to the subtotal, subtotal + tax = total.

### Phase 3 — Check the data (the business rules)

> **Rule** — one specific check written in code, which gives a result: pass, info, needs review,
> or reject.

**Stage: Vendor verification.** Is this a vendor we know, and are we allowed to pay them?

- First it matches by **tax ID**, the most reliable.
- Then by **exact name** (ignoring capitals, punctuation, "Pvt. Ltd." and so on).
- A **similar but not identical** name never counts as a match. "Brightline Office **Supply**"
  is not "Brightline Office **Supplies**". A lookalike name with new bank details is a classic
  fraud trick, so it goes to a person.

  > **Fuzzy matching** — measuring how similar two pieces of text are, as a score from 0 to 100.
  > We use a library called **rapidfuzz**. Similarity only ever *suggests*; it never verifies.

- If the vendor is **blocked** in the vendor master, the invoice is **rejected** (for example
  Sunvale, blocked after a failed food-safety audit).

**Stage: PO matching.** Which purchase order is this for, and does each invoice line match a PO line?

- It finds the PO by the number printed on the invoice (in the same company's data).
- Each invoice line is matched to a PO line by item code or description.
- A line that was **never ordered** goes to review.
- It also checks **how much of the PO is left**. If 60 of 100 wrenches were billed before, only
  40 remain, so billing 55 would be over-billing.

  > **Split PO / partial billing** — one PO paid over several invoices, for example 3 months of a
  > 6-month cleaning contract. That's normal and allowed, as long as the total stays within the PO.

**Stage: Duplicate detection.** Have we seen this invoice before (for the same company)?

> **Hash / SHA-256** — a "fingerprint" of a file: a long code calculated from every byte. Two
> identical files always have the same fingerprint, and changing even one dot changes it
> completely.

Each signal is sorted into one of three classes:

- **Confirmed duplicate, rejected.** Any of:
  - a **byte-identical file** (same fingerprint), even under a new filename;
  - the **same document text**, even if the file itself differs (for example re-saved);
  - the **same vendor, invoice number, date and amount**.
- **Possible duplicate, sent to a person.** Suspicious but not proof. Any of:
  - the same vendor and invoice number, but other details differ;
  - the same amount on nearly the same date;
  - very similar text.
- **Legitimate, not a duplicate.** Another invoice on the **same PO** (like the second shipment
  of a split PO). The app notes it but doesn't object.

**Stage: Financial validation.** It asks two separate questions:

1. **Does the invoice agree with itself?** Do the lines, tax and total add up? If not, it's
   simply *wrong*. Tolerance doesn't apply.
2. **Does it agree with the PO?** Is each price within the PO's tolerance (2%)? Is the currency
   right? Are the quantities still available on the PO?

> **Decimal** — a way of storing numbers exactly. Normal computer numbers (*floats*) can't store
> 0.1 exactly, so 0.1 + 0.2 becomes 0.30000000000000004. For money that's unacceptable, so every
> money calculation uses Python's `Decimal` type, which is exact to the paisa/cent.

### Phase 4 — Decide

**Stage: Decision.** All the rule results are combined with one simple law:

> **The worst result wins.**
> - Any rule says **reject** → **REJECTED**
> - Otherwise, any rule says **review** → **NEEDS REVIEW**
> - Otherwise → **APPROVED**

There is **no AI and no scoring** in this step. Any decision can be traced back to the exact
rules that caused it. The happy-path invoice passes **22 checks**.

The three outcomes:

| Outcome | Meaning | Example |
|---|---|---|
| **Approved** | Safe to send for payment | Everything matches the PO |
| **Needs review** | Something is unclear, so a person decides. The app never guesses. | Price 6% over the PO, or an unreadable invoice number |
| **Rejected** | Clearly must not be paid | Duplicate, or a blocked vendor |

There's also **Failed**, when the file itself can't be processed (a corrupt PDF, for example).

---

## 6. After the decision

### A person reviews

For **Needs review** invoices, a person opens the invoice and sees exactly what's wrong:
expected price, actual price and the difference. They can:

- **Correct** a field that was read wrongly (for example type the invoice number from a smudged
  scan). The app then **re-checks** everything with the corrected value.
- **Approve or reject.** Approving something a rule flagged needs an **override with a written
  reason**, for example "Rate increase agreed by procurement".

Every action needs the person's **name**, so every change is attributable to someone.

### The PO is "used up" safely

When an invoice is approved, the quantities it billed are **taken off the PO**, so the same goods
can't be billed again.

> **Race condition** — a bug when two things happen at the same time and interfere. Example: two
> invoices both try to take the last 10 wrenches at the same moment.

> **Atomic operation** — an action that happens completely or not at all, with nothing able to
> sneak in between. We use one database command that says "add this amount **only if** the
> total stays within the PO". The database does this atomically, so only one of the two racing
> invoices can succeed.

> **Transaction / rollback** — a group of database changes treated as one unit. If any part
> fails, all of it is undone (rolled back), so the data is never left half-changed.

### The audit log can't be secretly edited

Every important action (upload, decision, review, override, reset) is written to the audit log.

> **Append-only** — you can only add new entries, never change or delete old ones.

> **Hash chain** — each audit entry stores a fingerprint (hash) of itself **plus the previous
> entry's fingerprint**. If someone edits an old entry, its fingerprint changes and the chain
> "breaks" from that point. The Audit page has a check that confirms the chain is intact
> ("valid: true, 141 entries"). Blockchains use the same idea.

---

## 7. The live run view: watching each stage

When an invoice is processing, the **Run** page shows each stage turning from waiting to
running to done, with timings and messages.

> **Event** — a small record saved by the backend at each moment, such as "OCR started" or "OCR
> finished: 112 words at 94.4% confidence".

> **Server-Sent Events (SSE) / streaming** — a way for the server to push updates to the browser
> the moment they happen, instead of the browser asking again and again.

> **Polling** — the browser asking the server "anything new?" every few seconds. It's the
> backup if streaming is blocked.

> **Background worker** — the part of the backend that processes invoices behind the scenes, so
> the web page stays responsive while the work runs.

Because every event is **stored in the database**, refreshing the page loses nothing: the view
is rebuilt from stored events. **Nothing on that screen is fake animation.** It's the real
server's progress, with real timings.

The "Who is reading" panel shows the AI ladder live: main model trying, failing (with the
reason), the backup trying, then the local parser.

---

## 8. Each company's own data (spreadsheet upload)

A real client has their own vendors and POs. So before uploading invoices, they can upload a
**spreadsheet**:

> **Excel workbook / .xlsx** — an Excel file. Ours has three **sheets** (tabs): *Vendors*,
> *Purchase orders* and *PO lines*.

> **Dataset** — one company's full procurement data inside the app. The demo has "Demo company";
> uploading `Kestrel Foods.xlsx` creates "Kestrel Foods".

> **Validation** — checking data before accepting it. Every row is checked: required columns
> present, numbers valid, every PO's vendor exists in the Vendors sheet, every PO line points to
> a real PO, no duplicate codes.

It's saved **all or nothing** (one transaction): if anything is wrong, nothing is saved, and
you see exactly which row and column is wrong.

Each invoice remembers which dataset it was checked against, and the rules only look at **that
company's** vendors, POs and earlier invoices. That's why **the same invoice can get different
decisions for different companies**: one client may have negotiated a lower price, or blocked a
vendor.

> **Template** — an empty, correctly formatted spreadsheet you can download and fill in.

---

## 9. Keeping it free, safe and honest

- **No paid services.** The Gemini free tier is forced in the code on every request, with daily
  and per-minute caps.
- **Secrets stay secret.**

  > **API key** — a secret password that lets our app use Gemini. Whoever has it can use our account.

  > **Environment variable** — a setting stored on the server, outside the code. The API key and
  > database password live only there: never in the code, never on GitHub, never sent to the browser.

- **Synthetic data only.** Google's free tier may use submitted text to improve its products, so
  only made-up invoices are used.
- **Upload limits:** PDF only, 10 MB, 20 pages, 12 per minute, so nobody can overload it.
- **Honest labels:** if the local parser read an invoice, the screen says so.

---

## 10. How the live link works (hosting)

> **Hosting / deployment** — putting the app on a server on the internet so anyone can open it
> with a link.

| Service | What it does here | Cost |
|---|---|---|
| **GitHub** | Stores the code. Private repository. | Free |
| **Render** | Runs the app (frontend and backend together). Link: `invoiceai-6vhn.onrender.com` | Free plan |
| **Supabase** | Hosts the PostgreSQL database: all records **and** the uploaded PDFs | Free plan |
| **UptimeRobot** | Visits the app every 5 minutes | Free plan |

> **Repository (repo)** — a project's folder of code on GitHub, with its full history.

> **Commit / push** — a commit is a saved snapshot of the code; a push uploads commits to GitHub.
> Render **auto-deploys**: every push rebuilds and restarts the live app.

> **Docker** — packages the app with everything it needs (Python, Tesseract and so on) into a
> *container*, so it runs the same everywhere.

> **Region** — where in the world the server physically sits. Both Render and Supabase are in
> **Singapore**, close to India, so pages respond fast.

**Three problems we solved:**

1. **Free servers sleep.** Render's free plan sleeps after 15 idle minutes, so the next visitor
   waits about a minute. UptimeRobot's visit every 5 minutes keeps it awake. It visits
   `/api/health/deep`, which also queries the database, so Supabase (which pauses free databases
   after a week of no use) stays active too.

   > **Health check** — a special address that answers "I'm OK" (or not), used by monitors.

2. **Free servers forget files.** Render wipes its disk on every restart, so uploaded PDFs are
   stored **inside the database** instead. We tested a restart with the disk wiped: nothing was lost.

3. **Free servers are slow.** OCR on a scanned page took 60 seconds on Render's tiny CPU. We made
   Tesseract use one thread instead of fighting itself, and used 200 DPI instead of 300. It now
   takes about 13 seconds, and reads one tax ID more accurately.

   > **CPU** — the computer's processor. A free plan gets only a small share of one.

   > **Thread** — one line of work a program runs at the same time as others. Too many threads on a
   > tiny CPU slow each other down.

---

## 11. Testing: how we know it works

> **Test** — code that runs the app's code with known inputs and checks the outputs are right.

| Kind | Count | What it checks |
|---|---|---|
| **Backend tests** (pytest) | 292 | Each rule, the pipeline, uploads, datasets, the audit chain; run on both SQLite and PostgreSQL |
| **Frontend unit tests** (Vitest) | 28 | Screen logic, such as which stage is active |
| **Browser tests** (Playwright) | 23 | A robot browser clicks through the real app: upload, live run, review, search, and every page at phone, tablet and desktop size |

> **Edge case** — an unusual or tricky situation: a duplicate, a scan, a price over tolerance, a
> blocked vendor, a corrupt file. The demo samples are built to cover these.

> **Happy path** — the normal case where everything is correct and the invoice is approved.

---

## 12. Quick revision sheet

**One-minute explanation (say this in the interview):**

> "InvoiceAI automates invoice checking for an accounts payable team. You upload a PDF invoice,
> and it goes through a nine-stage pipeline in four phases. First it reads the document: a text
> PDF directly, a scan through OCR. Then Gemini extracts the fields, with a backup model and a
> local parser if Google is overloaded, and every value is checked against the page so the AI
> can't invent anything. Then plain Python rules check the vendor, match the purchase order,
> look for duplicates, and validate the money with exact decimals. Finally the worst rule
> result decides: approved, needs review, or rejected. The key design is: Gemini reads, Python
> decides, so every decision is explainable and repeatable. A person handles anything unclear,
> every action goes into a tamper-evident audit log, and each company can upload its own
> vendors and POs as a spreadsheet. It's live on free hosting: Render, Supabase, and UptimeRobot
> to keep it awake."

**Likely questions and short answers:**

| Question | Answer |
|---|---|
| Why not let the AI decide? | AI can be wrong and can't fully explain itself. Money decisions must be explainable and repeatable, so rules decide. |
| What if Gemini gives a wrong value? | Every value is searched for on the page (evidence score), and the numbers must add up. A value that isn't there, or doesn't reconcile, sends the invoice to review. |
| What if Gemini is down? | The backup model gets one try, then the local parser. The screen labels who read it. |
| How do you detect duplicates? | Conclusive signals reject it: an identical file fingerprint (SHA-256 hash), identical text, or the same vendor, number, date and amount. Weaker signals (same number, similar text) send it to a person. |
| Why Decimal? | Normal computer numbers can't store money exactly. Decimal is exact. |
| What does 2% tolerance mean? | An invoice price up to 2% above the PO price is accepted. Above that, a person reviews it. |
| How do you stop paying a PO twice? | Approved quantities are subtracted from the PO with one atomic database update, so two invoices can't take the same units. |
| How is the audit log tamper-evident? | Hash chain: each entry includes the previous entry's fingerprint, so editing any old entry breaks the chain. |
| Why does the same invoice get different decisions? | Decisions use each company's own data: a different negotiated price, or a blocked vendor. |
| What would you build next? | Reading invoices straight from an email inbox, and matching against goods receipts (proof the goods actually arrived), which is called a three-way match. |
| How much does it cost to run? | Nothing. Free tiers everywhere, with caps so cost can't grow. |

> **Goods receipt** — a record that ordered goods actually arrived.

> **Three-way match** — checking the invoice against both the PO *and* the goods receipt. We do
> the two-way match (invoice and PO) today.

**Honest limits to mention if asked:**

- It takes uploads; it doesn't read an email inbox yet.
- It doesn't check goods receipts (no three-way match yet).
- OCR on the free server takes about 13 seconds per scanned page, and very blurry or tiny
  single-digit numbers can be missed. Those go to review instead of being guessed.
- On the free plan, Gemini can be overloaded at busy times; the fallback keeps it working.
