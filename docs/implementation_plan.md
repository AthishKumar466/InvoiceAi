# InvoiceAI implementation plan

Case study PS-1, "Invoice processing: from PDF to decision". Verified against
official documentation on 6 November 2026.

## 1. What the guide requires

| Requirement | Source | How InvoiceAI meets it |
|---|---|---|
| A process that really executes on real input | Deliverable 1 | PDF upload runs a nine-stage backend pipeline |
| Live run view showing each stage as it executes | Deliverable 1 | Server-sent events from persisted stage records |
| Dashboard with history, status and outputs across runs | Deliverable 1 | Overview, Inbox and Analytics, all computed from the database |
| A reasoned decision with everything in between visible | PS-1 | Every rule stored with evidence and calculations |
| Clean and scanned PDFs, itemised or bundled lines, embedded or separate tax, implied POs, missing fields | PS-1 | Text and OCR paths; tax and PO logic in the rules engine |
| Approved vendors, PO amounts, tolerances, duplicate rules, split POs | PS-1 | Procurement database and allocation ledger |
| Two to four non-trivial edge cases | PS-1 | Duplicate, partial PO match, over tolerance, unreadable scan, plus split PO |
| Five-minute video, then a live demo with no slides | Deliverable 2 | Spoken script and runbook in `docs/` |
| No Zamp or Pace tooling | FAQ | Only independent open-source tools and the Gemini API |

The guide's strongest advice shapes the order of work: get the happy path running
first, add edge cases one at a time, and prefer three scenarios handled well over
ten handled badly.

## 2. Verified facts that changed the design

| Topic | Finding | Consequence |
|---|---|---|
| Model | `gemini-3.8-flash` was repeatedly overloaded (503) on 9 and 11 November | `gemini-3.6-flash` as the main model, `gemini-3.5-flash` as an automatic backup |
| Pricing | Standard tier is free for input and output; free-tier data may be used to improve Google products | Synthetic invoices only, with a visible notice |
| Thinking | The `minimal` level returns an error on this model | Use `low` |
| SDK | `google-genai` 3.0 needs Python 3.11 or newer; docs now show `client.interactions.create` | Python 3.12, Interactions API |
| Paid tiers | `service_tier` accepts `flex`, `priority` and others | Every request pins `service_tier="standard"` |
| Hidden calls | The SDK retries and auto-continues by default | Both disabled, so the usage counter is honest |
| Free quotas | Google no longer publishes per-model numbers | `MAX_GEMINI_CALLS_PER_DAY=30` remains a local guard |
| Hugging Face Docker Spaces | Now require a paid plan | Ruled out |
| Render Free | Disk is wiped on spin-down; about a minute to wake; free Postgres is deleted after 30 days | Render for compute only |
| Supabase Free | 500 MB database, 1 GB files, paused after a week idle | Database and PDF storage for the hosted demo |

## 3. Architecture

```
Browser (React, Vite, TypeScript, Tailwind, shadcn/ui, Motion, Recharts)
   |  REST + Server-Sent Events, same origin
FastAPI application (also serves the compiled frontend)
   |-- Pipeline runner (worker thread, writes every stage to the database)
   |     1 file validation        5 vendor verification
   |     2 PDF text extraction    6 PO matching
   |     3 OCR fallback           7 duplicate detection
   |     4 field extraction       8 financial validation
   |                              9 decision
   |-- Extraction: PyMuPDF -> Tesseract -> Gemini, or the labelled local parser
   |-- Rules engine: pure Python and Decimal; makes every financial decision
   |-- Review: corrections, re-validation, approve or reject
   `-- Append-only, hash-chained audit log
SQLite locally, PostgreSQL when hosted. Local disk or Supabase Storage for PDFs.
```

One rule governs the design: **Gemini reads, Python decides.** The model only
turns a document into structured fields. It never sees the PO data and has no
influence on the outcome except through the values it extracts, and those values
are independently checked against the page and against the invoice's own
arithmetic.

## 4. Database

The ten tables in the brief: `vendors`, `purchase_orders`, `po_line_items`,
`invoices`, `invoice_line_items`, `processing_runs`, `processing_events`,
`validation_results`, `decisions`, `review_actions`.

Five supporting tables: `audit_events` (append-only), `invoice_exceptions`
(resolvable work items), `po_allocations` (consumption ledger),
`extraction_cache` (SHA-256 keyed), `api_usage` (daily call counter).

Money and quantities are stored as scaled integers and read back as `Decimal`, so
SQLite and PostgreSQL behave identically and floats never touch a financial value.

## 5. API surface

| Area | Endpoints |
|---|---|
| Session | `GET/POST/DELETE /api/auth/session` |
| Invoices | `POST /api/invoices/upload`, `POST /api/invoices/check-hash`, `GET /api/invoices`, `GET /api/invoices/{id}` plus `/file`, `/pages/{n}`, `/extraction`, `/validation`, `/po-match`, `/decision`, `/audit` |
| Processing | `POST /api/invoices/{id}/process`, `GET /api/runs/{id}`, `GET /api/runs/{id}/events` (SSE) |
| Review | `POST /api/invoices/{id}/corrections`, `/review`, `/comments` |
| Exceptions | `GET /api/exceptions`, `POST /api/exceptions/{id}/resolve` |
| Procurement | `GET /api/vendors`, `GET /api/purchase-orders`, `POST /api/procurement/import/preview`, `/commit`, `GET /api/procurement/templates/{kind}` |
| Datasets | `GET /api/datasets`, `POST /api/datasets/preview`, `POST /api/datasets`, `GET /api/datasets/template`, `/sample`, `GET /api/datasets/{id}/export`, `DELETE /api/datasets/{id}`. The `X-Dataset-Id` header selects the dataset for every other call |
| Batches | `GET /api/runs/batch?ids=` for the upload page's batch board |
| Reporting | `GET /api/audit`, `GET /api/analytics/*`, `GET /api/settings/status` |

## 6. Screens and design system

Overview, Inbox, Upload, Live Processing, Invoice Detail, Exceptions, Procurement
(vendors, POs, PO detail, import), Audit Trail, Analytics, Settings.

Light-first tokens: off-white canvas, white surfaces, deep navy text, slate
secondary text, one restrained blue accent, and green, amber and red reserved for
status. Geist with tabular figures for money. Motion for page, list and stage
transitions, all respecting `prefers-reduced-motion`. Animations only ever
reveal events that really happened.

## 7. Extraction workflow

1. Validate the PDF and compute SHA-256.
2. Check the cache, so an identical document never costs a second API call.
3. Read the text layer with PyMuPDF. If it is empty or too thin, run Tesseract.
4. If a key and quota are available, send cleaned text to Gemini for structured
   JSON. Use native PDF input only when OCR quality is poor.
5. Otherwise run the local parser, labelled as local and never as AI.
6. Validate with Pydantic. Missing values stay missing.
7. **Ground every field:** find each value on the page and record its position.
   This drives the click-to-highlight preview and an evidence score that does not
   depend on any confidence number from the model.

## 8. Business rules

Outcomes are `APPROVED`, `NEEDS_REVIEW` and `REJECTED`. Every rule records its
code, result, evidence and calculation.

- **Approved** only when every check passes and no material uncertainty remains.
- **Needs review** for anything ambiguous, missing, partial or out of tolerance.
- **Rejected** only for confirmed policy violations backed by strong evidence, for
  example a blocked vendor matched on tax ID. A fuzzy name match to a blocked
  vendor goes to review, never to rejection.
- A corrected invoice is re-validated but never auto-approved; a person must
  confirm it.
- Approved quantities and values are consumed with atomic conditional updates, so
  two concurrent invoices cannot spend the same PO balance.

Full detail will live in `docs/business_rules.md`.

## 9. Synthetic data

Python generators with fixed seeds produce 10 vendors, 20 POs, 50 to 70 PO lines
and 25 to 30 invoice PDFs from one canonical dataset, across several layouts, date
formats, number formats and tax styles. History is created by running the real
pipeline over the seed invoices, so dashboard numbers are genuine. Seeded rows are
flagged and can be filtered out. The demo invoices are kept separate for live upload.

## 10. Testing

- Pytest for extraction, OCR, rules, Decimal maths, split POs, duplicates, review,
  audit, API failure handling and persistence.
- The real Gemini SDK exercised against a local mock server, so request shape and
  error handling are tested without spending quota. These tests are labelled as
  mocks. A separate opt-in smoke test uses a real key.
- End-to-end runs of each scenario using generated PDFs.
- Visual QA in a real browser for every screen at desktop, tablet and mobile widths.

## 11. Deployment

Primary target: one Docker service on Render Free, with Supabase Free for Postgres
and PDF storage. If the database is empty on boot, the app seeds itself. A
complete local run remains the fallback and needs no cloud account.

## 12. Risks

| Risk | Mitigation |
|---|---|
| No Gemini key is configured yet, so real extraction is untested | Mock-server tests now; a one-command smoke test once a key exists |
| Local parser may not generalise beyond the fixture layouts | It is the fallback, and uncertain output goes to review rather than being guessed |
| Free quota runs out mid-demo | Cache, local guard, labelled local fallback, rehearsed runbook |
| Render cold start of about a minute | Open the app before the interview; noted in the runbook |
| Render and Supabase accounts must be created by the user | Prepared config and step-by-step instructions |
| Supabase pauses after a week idle | Runbook reminder to open it before the demo |
