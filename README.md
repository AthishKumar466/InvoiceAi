# InvoiceAI

**Intelligent accounts payable automation.** InvoiceAI takes a vendor invoice PDF and produces
a reasoned decision, with everything that happened in between visible.

Built for the Zamp AI Solutions Analyst case study, Problem Statement 1: *Invoice processing,
from PDF to decision.*

## The problem

A mid-size company receives hundreds of vendor invoices a month. Someone opens each PDF, finds
the matching purchase order, checks that the numbers line up, and decides what to do. It is
repetitive and slow, and it is where expensive mistakes happen. The invoices are messy too:
different layouts, scanned images, bundled lines, embedded tax, and missing fields.

## What it does

1. Takes an invoice PDF, digital or scanned.
2. Extracts the fields with Gemini, or with a clearly labelled local parser.
3. Checks every value against the page itself.
4. Verifies the vendor, matches the purchase order line by line, and looks for duplicates.
5. Recalculates all the money and compares it with the PO, its tolerance and its balance.
6. Decides: **Approved**, **Needs review** or **Rejected**, and explains why.
7. Lets a person correct, approve or reject, with a complete audit trail.

**Gemini reads. Python decides.** The model only extracts fields. It never sees PO data and
never makes a decision, so every outcome can be explained and repeated.

## Key features

- **Your own procurement data.** Upload a company's vendors, POs and PO lines as one Excel
  workbook, validated in full before anything is saved, and choose which company's data
  invoices are checked against. Each invoice records the dataset it was decided with.
- **Live pipeline view.** Four steps and nine stages stream from real backend events, with
  server-measured times, and it shows which model is reading: main, backup or local parser.
- **Resilient AI reading.** If the main model is overloaded, slow or rate-limited, a backup
  model takes over; batches queue for AI capacity instead of degrading.
- **Evidence on the page.** Hover a field to highlight where it came from on the PDF.
- **Deterministic rules.** 27 rule codes, each recording its evidence and calculation.
- **Exact money.** `Decimal` throughout, with no floats on SQLite or PostgreSQL.
- **Split PO tracking.** Consumption is atomic, so concurrent invoices cannot overspend a PO.
- **Layered duplicate detection.** Separates confirmed, possible and legitimate.
- **Human review.** Corrections re-run the rules and never approve by themselves.
- **Append-only audit trail.** Hash-chained, so later edits are detectable.
- **Batch upload.** Up to 12 PDFs at once, each followed live to its decision.
- **Procurement import.** Whole datasets from Excel, or single record types from CSV, both
  with a preview and an all-or-nothing commit.
- **No cost.** The free tier is pinned in code, results are cached, and nothing paid is used.

## Architecture

```
Browser (React)  <-- REST and Server-Sent Events -->  FastAPI (one service)
                                                        |-- Pipeline: nine stages
                                                        |-- Extraction: PyMuPDF, Tesseract, Gemini
                                                        |-- Rules engine: Python and Decimal
                                                        |-- Review and audit
                                                      SQLite or PostgreSQL
                                                      PDFs on local disk, or in the database when hosted
```

See [docs/architecture.md](docs/architecture.md).

## Tech stack

| Area | Technology |
|---|---|
| Frontend | React, Vite, TypeScript, Tailwind CSS, shadcn/ui, Motion, Recharts, Lucide |
| Backend | Python 3.12, FastAPI, Pydantic, SQLAlchemy |
| AI | Google Gemini Developer API (`gemini-3.6-flash`), `google-genai` SDK |
| Documents | PyMuPDF, Tesseract OCR, Pillow, ReportLab |
| Data | SQLite locally, PostgreSQL when hosted |

## Directory structure

```
backend/
  app/                 the application (see docs/architecture.md)
  data_generation/     synthetic dataset generators
  scripts/             the Gemini smoke test
  tests/               backend tests
frontend/
  src/                 the React application
  e2e/                 browser tests
sample_data/           canonical data and generated invoices (see its README)
docs/                  architecture, rules, demo material
scripts/               setup and toolchain
```

## Prerequisites

- Python 3.11 or newer
- Node.js 20 or newer
- Tesseract OCR, for scanned invoices

If you don't have these, this installs them inside the project, without sudo:

```bash
make toolchain
```

## Local installation

```bash
make setup
```

```bash
make start
```

Open http://localhost:8000. The database is created and seeded on first start, and no cloud
account is needed.

## Environment setup

`make setup` creates `.env` from [.env.example](.env.example), which documents every setting.
With nothing filled in, the app runs fully locally: SQLite, local files and the local parser.

## API configuration

1. Create a free key at https://aistudio.google.com/apikey. Do not enable billing.
2. Add it to `.env`:

```
GEMINI_API_KEY=your-key-here
GEMINI_MODEL=gemini-3.6-flash
MAX_GEMINI_CALLS_PER_DAY=30
MAX_GEMINI_CALLS_PER_MINUTE=5
```

3. Confirm it works. This makes one real call, on a synthetic invoice:

```bash
make smoke
```

**Usage limits.** Every request to Google passes through one gate, which allows at most
`MAX_GEMINI_CALLS_PER_DAY` calls a day and `MAX_GEMINI_CALLS_PER_MINUTE` a minute. Retries,
connection tests and the smoke test all count. A document that has been read once is cached
and never sent again, and resetting the demo data keeps both the cache and the count. When a
limit is reached, extraction switches to the labelled local parser, so nothing fails. Settings
shows the count. These are local safety settings, not Google's actual quota. With billing never
enabled, Google's free tier cannot charge you anyway.

Unpaid Gemini usage may be used by Google to improve its products, so use synthetic invoices only.

## Database setup

Nothing is needed locally. SQLite is created in `data/` on first start. To use PostgreSQL, set
`DATABASE_URL`. To rebuild the local database:

```bash
make reset
```

## Sample data generation

The dataset is already in `sample_data/`. To regenerate and validate it:

```bash
make data
```

Fixed seeds make the output byte-identical each time. Every invoice and its expected result is
listed in [sample_data/README.md](sample_data/README.md).

## Running

| Command | Purpose |
|---|---|
| `make start` | Run the complete app at http://localhost:8000 |
| `make dev` | Run the API with reload. Run `npm run dev` in `frontend/` alongside it. |
| `make build` | Rebuild the frontend |

## Running tests

| Command | What it covers |
|---|---|
| `make test` | Backend and frontend unit tests |
| `make test-postgres` | The backend tests on real PostgreSQL |
| `make e2e` | Every scenario in a real browser, using real PDFs |
| `make smoke` | One real Gemini call |

Tests use a local mock of the Gemini API, so they spend no quota. Only `make smoke` calls Google.

## Deployment

Render Free runs the app, one Supabase Free PostgreSQL database holds every record and PDF,
and an UptimeRobot monitor keeps both awake, all at no cost and with no card. App and database
are both in Singapore. Step by step, with the checks to run before submitting the link:
[docs/deployment.md](docs/deployment.md).

## Security notes

- Secrets exist only in server environment variables, and are never sent to the browser.
- Set `APP_ACCESS_PASSWORD` on any public deployment. This protects the shared free quota.
- Uploads are limited by size, type and rate, and stored files are named by hash.
- Errors returned to users are generic, and logs redact keys.
- Reviewer actions need a named session, and every action is audited.
- All data here is fictional. Do not upload real invoices to the free Gemini tier.

## Known limitations

See [docs/known_limitations.md](docs/known_limitations.md). The main ones: it takes uploads
rather than reading an inbox, it matches to POs but not goods receipts, access is one shared
password, and the local parser is tuned to the sample layouts.

## Documentation

| Document | Purpose |
|---|---|
| [Architecture](docs/architecture.md) | How it works and why |
| [Business rules](docs/business_rules.md) | Every rule and threshold |
| [Known limitations](docs/known_limitations.md) | What it does not do |
| [Deployment](docs/deployment.md) | Going live at no cost |
| [Acceptance checklist](docs/acceptance_checklist.md) | What has been tested, and what has not |
| [Demo script](docs/demo_script_5min.md) | The five-minute video |
| [Demo runbook](docs/demo_runbook.md) | Preparing and running the demo |
| [Interview notes](docs/interview_questions.md) | Likely questions and answers |
