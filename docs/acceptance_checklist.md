# Acceptance checklist

Status of every item in the project brief, as first tested on 6 November 2026 and re-tested
on 11 November after adding procurement datasets, the live model view and the AI queue. An item
is ticked only if it was actually exercised.

**Tests on the final code**

| Suite | Result |
|---|---|
| Backend, on SQLite | 292 passed |
| Backend, on real PostgreSQL 18 | 292 passed |
| Frontend unit tests | 28 passed |
| Browser end-to-end tests, in real Chromium | 23 passed |
| Dataset validation, including byte-identical regeneration | Passed |
| Clean checkout built and run from nothing | Passed |
| Hosted-mode rehearsal: PostgreSQL, password, restart | Passed |
| Live Gemini smoke test, 9 November | Passed on `gemini-3.6-flash`: every field correct in 14.8s. `gemini-3.8-flash` answered 503, "high demand". |
| Live end to end, 11 November | Fresh app, real Gemini, all 10 demo invoices uploaded through the API: 10 of 10 decisions correct. 8 read by Gemini (2 of them by the backup model, after a 503 and a rate limit on the main one), 2 by the local parser after Google rate-limited the burst. `gemini-3.8-flash` still answered 503. |
| Client spreadsheet in the browser, 11 November | The sample client workbook uploaded through the dialog, previewed as valid and saved as a dataset. With real Gemini, the happy-path invoice went to review against it (toner +8.97% over the client's PO price) and the clean scan was approved. |
| Hosted rehearsal, 11 November | Production mode on PostgreSQL with PDFs stored in the database: seeded, real Gemini read a text and a scanned invoice, peak memory 305 MB. Restarted with the local disk wiped: all invoices, PDFs, previews and cached results survived. |
| Linux build check, 11 November | All 63 pinned Python packages downloaded as Linux wheels for Python 3.12; the frontend lockfile has the Linux builds of Rolldown, Tailwind, LightningCSS and TypeScript. |
| Live backup handover in the browser, 11 November | With `gemini-3.8-flash` as the main model on a scratch copy, the view showed it reading, then timing out at 45.4s, then `gemini-3.6-flash` reading the invoice in 3.0s. The invoice was approved. |

## Functionality

- [x] Frontend starts
- [x] Backend starts
- [x] Database initialises
- [x] Sample data is generated
- [x] Digital PDFs are accepted
- [x] Scanned PDFs enter the OCR workflow
- [x] Gemini extraction works when configured. Verified live on 9 and 11 November with
      `gemini-3.6-flash`, and the backup `gemini-3.5-flash` took over after a real 503.
      `gemini-3.8-flash` was overloaded both days and answered 503.
- [x] Local fallback is correctly labelled
- [x] Purchase orders are matched
- [x] Vendors are verified
- [x] Duplicate detection works
- [x] Split PO invoices are handled
- [x] Tolerance calculations are correct, including the exact boundary
- [x] Decisions are explainable
- [x] Human review works
- [x] Audit trail persists, across a restart
- [x] Dashboard uses real database records
- [x] A client's procurement spreadsheet becomes a dataset, validated in full first
- [x] Invoices are checked only against the dataset recorded at upload
- [x] The live view shows which model is reading, and any handover to the backup
- [x] A batch of uploads queues for AI capacity and each invoice is followed to its decision
- [x] Live processing updates are genuine
- [x] Errors are handled gracefully

## Design

- [x] All major screens are implemented
- [x] Design system is consistent, from one set of tokens
- [x] Dashboard is visually polished
- [x] Invoice details are easy to understand
- [x] Live processing is clear
- [x] Tables are readable
- [x] Animations are smooth (confirmed on screen; a recording will show them best)
- [x] Reduced motion works
- [x] Responsive layout works, with no overflow at 1440, 1100, 768 or 390 pixels
- [x] No broken buttons or interactions in the tested flows
- [x] No console errors on any screen

## Delivery

- [x] README is complete
- [x] `.env.example` is ready
- [x] No API secrets in tracked files
- [x] Sample PDFs are ready
- [x] Automated tests are available
- [x] Local startup works from a clean setup
- [ ] **Cloud deployment is tested.** Needs your Render and Supabase accounts. The configuration
      is ready, and the hosted settings were rehearsed locally. The Docker image has not been
      built, because Docker is not installed on this machine.
- [x] Demo script is written, at 571 spoken words
- [x] Demo runbook is prepared
- [x] Interview notes are prepared
- [x] Known limitations are documented

## What only you can do

1. Deploy, following `docs/deployment.md`, then test the link from another device.
2. Record the five-minute video.
