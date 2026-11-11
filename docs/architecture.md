# Architecture

InvoiceAI turns a vendor invoice PDF into a reasoned decision, with every step visible.
This page explains how it is built and why.

## The one idea that shapes everything

**Gemini reads. Python decides.**

A language model is good at reading messy documents and bad at being accountable for
money. So the model is confined to one job: turning a document into structured fields. It
never sees purchase order data and it never makes a decision. Every rule that approves,
flags or rejects an invoice is plain Python that gives the same answer every time.

The model's output is not simply trusted either. Each value is searched for on the page,
and the invoice's own arithmetic is recalculated. A value the page does not support sends
the invoice to a person, however confident the model was.

## Whose data an invoice is checked against

Invoices are checked against one company's **procurement dataset**: its vendor master, its
purchase orders and their lines. The demo company ships with the app. A client brings their
own by uploading one Excel workbook with three sheets (Vendors, Purchase orders, PO lines).

- **Upload is all or nothing.** Every row of every sheet is validated first, including the
  links between sheets (a PO's vendor must be on the Vendors sheet, a line's PO on the
  Purchase orders sheet). The dataset and all its rows are then written in one transaction.
  A preview shows the result before anything is saved.
- **The browser says which dataset it is working in** with an `X-Dataset-Id` header on every
  request. Lists, analytics, exceptions and the duplicate warning follow it.
- **An invoice records its dataset at upload**, in `invoices.dataset_id`. Processing, review
  and reprocessing all use that recorded dataset, never whatever someone has selected since,
  so a decision can always be traced to the data it was made with.
- **The rules only look inside that dataset.** Vendor lookup, PO lookup and duplicate
  detection are all filtered by it, so two companies can both have a `VEN-001` or a
  `PO-2026-0201` without either seeing the other's.
- **Codes stay the company's own.** A vendor keeps its code (`SUP-101`) for display, and an
  internal key (`ds2-SUP-101`) keeps keys unique across companies. The demo dataset's codes
  double as keys, so the demo data reads naturally.
- **Data behind a decision is kept.** A dataset that any invoice was checked against cannot
  be deleted. Any dataset can be exported in the upload format, edited, and uploaded again.

## Process map

```mermaid
flowchart TD
    A[Invoice PDF] --> B[1 File validation]
    B -->|not a usable PDF| X[Failed: visible on the first stage]
    B --> C[2 PDF text extraction]
    C -->|text layer found| E[4 Field extraction]
    C -->|no text layer| D[3 OCR fallback]
    D --> E
    E --> F[5 Vendor verification]
    F --> G[6 Purchase order matching]
    G --> H[7 Duplicate detection]
    H --> I[8 Financial validation]
    I --> J{9 Decision}
    J -->|every check passes| K[APPROVED]
    J -->|anything uncertain| L[NEEDS_REVIEW]
    J -->|confirmed violation| M[REJECTED]
    L --> N[Human review]
    N -->|correct data| O[Re-run stages 5 to 9]
    O --> N
    N -->|approve or reject, with a reason| P[Final decision]
```

## System layout

```mermaid
flowchart LR
    subgraph Browser
      UI[React app]
    end
    subgraph Service["One FastAPI service"]
      API[REST API and SSE]
      PIPE[Pipeline worker threads]
      EXT[Extraction]
      RULES[Rules engine]
      REV[Review]
      AUD[Audit log]
    end
    UI <-->|REST and Server-Sent Events| API
    API --> PIPE
    PIPE --> EXT
    PIPE --> RULES
    API --> REV
    REV --> RULES
    PIPE --> AUD
    REV --> AUD
    EXT -.->|document text only| GEM[Gemini API]
    PIPE --> DB[(SQLite or PostgreSQL)]
    API --> DB
    API --> FILES[(Local disk or Supabase Storage)]
```

It is deliberately one service. There is no queue, broker or vector store, because a thread
pool and a database are enough at this scale, and fewer parts means fewer ways for a live
demo to fail.

| Part | Technology | Why |
|---|---|---|
| Frontend | React, Vite, TypeScript, Tailwind, shadcn/ui, Motion, Recharts | Compiled and served by the same service |
| API | FastAPI, Pydantic | Typed, and streams responses for the live view |
| Database | SQLAlchemy on SQLite or PostgreSQL | Local needs no account; hosted needs durability |
| PDF | PyMuPDF | Text with word positions, and page rendering |
| OCR | Tesseract | Free, runs locally, gives word positions and confidence |
| AI | Gemini through `google-genai` | Free tier, structured output, reads PDFs directly |
| Matching | RapidFuzz | Controlled fuzzy matching with explicit thresholds |

## Backend structure

```
backend/app/
  main.py            app setup, security headers, serves the frontend
  config.py          settings from the environment
  db.py              engine, exact-value column types
  models.py          the 15 tables
  security.py        sessions, rate limits, log redaction
  storage.py         local disk or Supabase Storage
  audit.py           append-only, hash-chained log
  review.py          corrections, approve, reject
  imports.py         procurement CSV validation
  extraction/
    document.py      reads PDFs into positioned words
    ocr.py           Tesseract, with deskewing
    normalize.py     amounts, dates, identifiers
    schema.py        extraction models
    local_parser.py  the non-AI fallback parser
    gemini_client.py the Gemini call and its safeguards
    grounding.py     finds each value on the page, scores the evidence
    service.py       chooses the route: cache, Gemini or local
  rules/
    extraction_checks.py, vendor.py, po_match.py,
    duplicates.py, financial.py, decision.py, allocation.py
  pipeline/
    runner.py        the nine stages and event recording
    intake.py        accepts a document
    worker.py        background threads, restart recovery
  api/               HTTP routes
```

## How the live view stays honest

Every stage writes a row to `processing_events` when it starts and when it finishes, and
each row is committed at once. The live view only reads those rows.

1. `GET /api/runs/{id}` rebuilds the full state from stored events, so a refresh loses
   nothing.
2. `GET /api/runs/{id}/events` streams new events by Server-Sent Events. It is a tail of the
   same table, so joining late or reconnecting replays the truth.
3. If a proxy breaks the stream, the page falls back to polling.

Stages often finish in milliseconds. The page reveals real events in their real order, at
most one every 170 ms, so people can read them. The times shown are always the server's
measurements. With reduced motion on, there is no pacing at all.

Some stages also record **steps inside the stage**, as `progress` events that never change
the stage's status. Field extraction uses them to say which model is working: the request
sent to the main model, a failure and the handover to the backup model, a wait for a
per-minute slot, a cached result, or the switch to the local parser. The view draws them as
a ladder of readers (main model, backup model, local parser), each with its live state and
timing, and the event log lists every stored event with the server's timestamp.

The page draws the pipeline as four steps: read the document (stages 1 to 3), extract the
fields (stage 4), check the data against the dataset (stages 5 to 8), decide (stage 9).

## Exact money

SQLite has no exact numeric type: a `NUMERIC` column quietly becomes a float. So money and
quantities are stored as scaled integers through a `ScaledDecimal` column type, and they
come back as `Decimal`. This behaves identically on SQLite and PostgreSQL. Amounts leave the
API as strings, because JSON numbers are floats, and the browser only ever formats them.

## Concurrency

Two invoices could race for the last units on a PO. Consumption is one conditional update:

```sql
UPDATE po_line_items
SET consumed_quantity = consumed_quantity + :quantity, ...
WHERE id = :line AND consumed_quantity <= :ceiling - :quantity
```

The database applies that atomically, so only one can win. The loser's transaction rolls
back, including its decision, and the invoice goes to review. A test races eight threads for
a line with room for two, and exactly two succeed, on both databases.

## Data model

Ten core tables: `vendors`, `purchase_orders`, `po_line_items`, `invoices`,
`invoice_line_items`, `processing_runs`, `processing_events`, `validation_results`,
`decisions`, `review_actions`.

Seven supporting tables: `procurement_datasets` (whose data a vendor, PO or invoice belongs
to), `audit_events`, `invoice_exceptions`, `po_allocations` (the consumption ledger),
`extraction_cache`, `api_usage`, and `schema_info`, which records the schema version.

There is no migration framework. Every row is demonstration data that can be rebuilt, so when
`SCHEMA_VERSION` changes, startup drops and recreates the tables and seeds again, keeping the
Gemini cache and the usage counter. A production system would use Alembic migrations.

Decisions are never overwritten. A new decision marks the previous one as superseded, so the
full history survives.

## Free-tier safeguards

- `service_tier` is pinned to `standard` on every request, so a call cannot select a paid tier.
- The SDK's automatic retries and continuation are off. Either could spend quota that the
  local counter would not see.
- A document with a cached result is never sent again, unless reprocessing explicitly asks.
- One gate stands in front of every request to Google: extraction, retries, the connection test
  and the smoke test. It allows `MAX_GEMINI_CALLS_PER_MINUTE` calls a minute, held in memory, and
  `MAX_GEMINI_CALLS_PER_DAY` a day, taken with an atomic database update.
- The per-minute limit queues rather than refuses: a document waits for the next free slot, for
  up to `GEMINI_QUEUE_WAIT_SECONDS` (75), and the live view counts down. A batch of uploads is
  therefore read by Gemini instead of spilling over to the local parser. The daily limit never
  waits. The connection test never waits either.
- Resetting the demo data keeps the cache and the usage count, so a reset can neither resend
  documents nor reset the daily allowance.
- `store` is false, so the service keeps no copy of the interaction.

If the main model is overloaded, times out or is rate-limited, the backup model
(`GEMINI_FALLBACK_MODEL`) gets one try through the same gate. The local parser is always
available after that, so the app keeps working if Gemini does not.
