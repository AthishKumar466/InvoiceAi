# Known limitations

Written honestly, so that nothing here comes as a surprise in the interview.

## Not yet verified

| Item | Status | What closes it |
|---|---|---|
| The Docker image | Not built here: Docker is not installed on the development machine. Every Python package was confirmed to have a Linux build for Python 3.12, and the frontend lockfile includes the Linux builds of its tools | Deploying to Render builds it |
| A public URL | Not deployed, because it needs your GitHub, Supabase and Render accounts | Follow `docs/deployment.md`, then test from another device |

PostgreSQL itself is verified: the full backend suite passes on a real local PostgreSQL 18.
Gemini is verified too: a live extraction on 9 November returned every field correctly. The
hosted configuration was rehearsed on 11 November: production mode on PostgreSQL with PDFs in
the database, real Gemini, a scanned invoice (peak memory 305 MB of Render's 512 MB), and a
restart with the local disk wiped that lost nothing.

## Hosting

- **Documents are stored in PostgreSQL.** Simple and durable for a demo, and it uses the free
  500 MB: thousands of sample-sized PDFs. A larger system would use object storage; the app
  still supports a Supabase Storage bucket (`STORAGE_BACKEND=supabase`), tested only against a stub.
- **Free instances are small.** OCR on a scanned page can take several seconds on Render's free
  CPU, so expect the OCR stage to be slower on the link than locally.
- **The link stays awake only while the uptime monitor runs.** Without it, the first visit after
  15 idle minutes waits about a minute, and the database pauses after a week.
- **Render may restart a free service at any time.** A run in progress is then marked
  interrupted and can be processed again; nothing else is lost.

## Gemini on the free tier

- **Speed varies a lot.** On 9 November a one-word prompt took 46 seconds, and a full invoice
  took 15. The timeout is `GEMINI_TIMEOUT_SECONDS`, 45 by default. A timed-out invoice falls back
  to the local parser, so nothing fails, but a slow day means a visible wait in the live view.
- **Models get overloaded.** `gemini-3.8-flash` answered 503, "high demand", on both 9 and 11
  November, so the app uses `gemini-3.6-flash`. Even that model occasionally answers 503. When
  it does, or when it times out or hits a rate limit, the document is sent once to the backup
  model, `gemini-3.5-flash`. Only if both fail does the local parser take over. A document never
  costs more than two requests.
- **Bursts wait.** The app allows 5 Gemini calls a minute, below Google's free-tier rate, so a
  batch of uploads queues for slots and is read by Gemini, with the wait shown live. A document
  waits at most 75 seconds (`GEMINI_QUEUE_WAIT_SECONDS`); after that the local parser reads it,
  labelled as local. A 12-invoice batch therefore takes a few minutes.
- **A slow main model costs up to 45 seconds before the backup is tried.** On 11 November
  `gemini-3.8-flash` hung until the timeout and `gemini-3.6-flash` then answered in 3 seconds.
  Lowering `GEMINI_TIMEOUT_SECONDS` hands over sooner, at the risk of giving up on a model that
  was merely slow.

## Procurement datasets

- **No migrations.** A schema change rebuilds the demo database on startup (keeping the Gemini
  cache and usage count). Uploaded datasets and invoices are lost when that happens, which is
  acceptable for demonstration data only. Production would use Alembic.
- **The bill-to company is not checked.** An invoice addressed to a different company is only
  caught indirectly, by the vendor and PO checks. Checking it properly needs the company's own
  name and tax ID stored with its dataset.
- **No per-company permissions.** Anyone signed in can switch to and see any dataset. A real
  multi-company system would tie datasets to users and roles.
- **Spreadsheet formulas are read as their saved values.** A workbook saved by Excel or Google
  Sheets has them; one written by a script without calculation may not.
- **The audit trail is shared.** It lists events from every dataset, each naming its dataset.

## Scope

- **Upload only.** The case study says invoices arrive by email. An email inbox would be the
  next input channel, and the pipeline would not need to change.
- **Two-way matching.** Invoices are matched to POs, not to goods receipts, so the system
  cannot confirm that goods actually arrived.
- **No credit notes or partial payments.** A credit note would need negative allocations.
- **No payment.** Approved means cleared for payment processing, and nothing is ever paid.
- **No currency conversion.** Totals are shown per currency, since a made-up exchange rate
  would be worse than none.

## Extraction

- **The local parser is a heuristic.** It reads all six sample layouts exactly and was written
  with them in view. On unfamiliar layouts it will miss things, and the rules send those
  invoices to review rather than guess. Gemini is the general-purpose reader.
- **Multi-page tables are untested.** A second page of terms works, but a line item table that
  runs across pages has not been exercised.
- **OCR is English only.** Tesseract is installed with English data.
- **Scan quality matters.** Long codes get low OCR confidence even when read correctly, so
  small-print invoice numbers go to a person. That is safe, but it costs reviewer time.
- **Handwriting is out of scope.**

## Rules

- **One tax rate per PO.** Mixed-rate invoices would be flagged for review.
- **One tolerance value.** The same percentage applies to price, quantity and value.
- **Vendor matching is for an Indian and Western context.** Name normalisation knows common
  legal suffixes in English and German only.
- **Reviewing resolves everything at once.** Approving an invoice closes all its exceptions.

## Security and access

- **One shared password.** There are no individual accounts, and the reviewer's name is
  self-declared. Segregation of duties would need real identity.
- **Rate limits are per process and in memory.** They reset on restart and would not span
  several servers.
- **The audit log detects tampering. It does not prevent it.** Someone with database access
  could rewrite it, and the hash chain would show that it happened.
- **Demo reset rebuilds the audit log too.** It resets an environment. It is not a way to
  edit history, and `ALLOW_DEMO_RESET=false` disables it. It keeps the Gemini cache and the
  daily call count, so it cannot reset the API limit.
- **The per-minute limit is held in memory.** A restart clears it. The daily limit is in the
  database and survives restarts.

## Hosting

- **Render Free sleeps** after 15 idle minutes and takes about a minute to wake.
- **It is slow.** A free instance has a small fraction of a CPU, so OCR that takes a second
  locally can take several times longer.
- **Without Supabase, data is temporary.** Render's disk is wiped on restart. The app reseeds
  itself and Settings shows a warning, but uploads are lost.
- **Supabase Free pauses** after a week of inactivity.
- **Scale.** Analytics aggregates in Python, and there are no database migrations. Both suit a
  demo and would need replacing for production.
