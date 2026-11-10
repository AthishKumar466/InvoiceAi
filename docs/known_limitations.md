# Known limitations

Written honestly, so that nothing here comes as a surprise in the interview.

## Not yet verified

| Item | Status | What closes it |
|---|---|---|
| The Docker image | Not built: Docker is not installed on the development machine | Deploying to Render builds it |
| A public URL | Not deployed, because it needs your Render account | Follow `docs/deployment.md`, then test from another device |
| Supabase Storage | Request format tested against a stub, never the live service | Deploying with Supabase |

PostgreSQL itself is verified: the full backend suite passes on a real local PostgreSQL 18.
Gemini is verified too: a live extraction on 9 November returned every field correctly.

## Gemini on the free tier

- **Speed varies a lot.** On 9 November a one-word prompt took 46 seconds, and a full invoice
  took 15. The timeout is `GEMINI_TIMEOUT_SECONDS`, 45 by default. A timed-out invoice falls back
  to the local parser, so nothing fails, but a slow day means a visible wait in the live view.
- **Models get overloaded.** `gemini-3.8-flash` answered 503, "high demand", on both 9 and 11
  November, so the app uses `gemini-3.6-flash`. Even that model occasionally answers 503. When
  it does, or when it times out or hits a rate limit, the document is sent once to the backup
  model, `gemini-3.5-flash`. Only if both fail does the local parser take over. A document never
  costs more than two requests.
- **Bursts fall back to the local parser.** Google's free tier rate-limits quick bursts, and the
  app's own limit is 5 calls a minute. Uploading ten invoices at once sends the later ones to the
  local parser. The decisions are still correct, but they are labelled local, not Gemini. Upload
  one at a time in the demo.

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
