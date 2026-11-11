# Demo runbook

The guide says one failure in a live demo is hard to recover from. This page is how to avoid
one, and what to do if something goes wrong anyway.

## The day before

- [ ] Run the whole demo once, out loud, against a clock.
- [ ] Run `make smoke` if you plan to use Gemini, and confirm it passes. It costs one call.
- [ ] If the main model is overloaded, the backup model (`GEMINI_FALLBACK_MODEL`) takes over by
      itself. If a whole model is down that day, swap the two names in `.env` and restart.
- [ ] A batch of uploads is fine: past 5 a minute, invoices wait for a Gemini slot (shown live)
      instead of falling back. For the recording, one at a time is still easier to narrate.
- [ ] Download the sample PDFs and `sample_data/procurement/sample_client_procurement.xlsx`
      to a folder you can reach quickly. The workbook is also on the Upload page.

## An hour before

- [ ] **Hosted:** open the app, because a free instance takes about a minute to wake.
- [ ] **Supabase:** open your project dashboard, because free projects pause after a week idle.
- [ ] Go to **Settings** and check that the database and OCR show green.
- [ ] Check the **API usage** counter. Each new document uses one call of the daily limit, and a
      document you have already run is free, because its result is cached. A reset keeps the cache.
- [ ] Click **Reset demo data** so that the duplicate and split scenarios start clean. A reset also
      removes uploaded datasets, so the client-data segment starts from the demo company.
- [ ] Check the header says **Checking against Demo company** before you start.

## Just before

- [ ] Close other tabs, silence notifications, and zoom the browser to about 110%.
- [ ] Open the app on the **Overview** page.
- [ ] Keep this page and `demo_script_5min.md` on a second screen.

## Running the app locally

```bash
make start
```

The app runs at http://localhost:8000. If a stale state gets in the way:

```bash
make reset
```

## Order of play

| # | Run | Expect | Point to make |
|---|---|---|---|
| 1 | `01_happy_path_brightline.pdf` | Approved, 22 checks | Stages are real events; hover a field to find it on the page |
| 2 | `02_duplicate_renamed_copy.pdf` | Rejected | Same bytes, new filename; consumes nothing |
| 3 | `04_over_tolerance_northgate.pdf` | Needs review | +6.5% against a 2% tolerance, with the calculation shown |
| 4 | Approve number 3 with an override | Approved | Named person, reason and audit entry |

**Extra scenarios for the live interview**, which has more time than the video:

| # | Run | Expect | Point to make |
|---|---|---|---|
| 5 | `05_within_tolerance_saffron.pdf` | Approved with a note | +1.25% is inside tolerance and still explained |
| 6 | `03_partial_po_match_helix.pdf` | Needs review | Two lines match, one was never ordered |
| 7 | `06_scanned_unreadable_evergreen.pdf` | Needs review | OCR path; the number is unreadable, so it asks rather than guesses |
| 8 | Correct number 7 with `EFM/BLR/1056` | Still needs review | Re-validates, then waits for a person; no silent approval |
| 9 | `07_scanned_clean_cobalt.pdf` | Approved | A clean scan goes straight through OCR |
| 10 | `08` then `09` | Both approved | Split PO: the second is not a duplicate |
| 11 | `10_split_po_overbilled_alpenwerk.pdf` | Needs review | Try to approve it: the app refuses, even with an override |

Good seeded examples to open from the Inbox:

| Invoice | Shows |
|---|---|
| `BSP-7781` | A lookalike vendor with an unknown tax ID |
| `NG-INV-20544` | No PO reference: one PO is suggested, not assumed |
| `HPI-26-302` | A correct OCR reading sent to review, because nothing can confirm it |
| `OGT/771` | A blocked vendor, rejected |
| `EFM/BLR/1012` | A bundled line that ties to the PO's whole remaining balance |
| `LUMEN-0163` | Tax-inclusive prices compared net of tax |

## If something goes wrong

| What happens | What to do | What to say |
|---|---|---|
| Gemini fails or hits its limit | Nothing. The app falls back by itself and labels it. | "The API is unavailable, so the labelled local parser took over. That's the designed behaviour." |
| A sample shows "Cached Gemini" | Nothing, or use **Reprocess, ignoring the cache** for a fresh call. | "This file was already read, so it isn't sent to Google twice." |
| An invoice is unexpectedly a duplicate | You have run it before. Use Reset demo data. | "That's the duplicate check working, because I ran this in rehearsal." |
| The hosted app is asleep | Wait about a minute. | "It's on a free tier, so it sleeps when idle." |
| The hosted app will not load | Switch to `make start` locally. | "I'll run the same build locally." |
| The live stream stalls | Refresh the page. | "State is stored, so a refresh rebuilds it from the database." |
| An upload is rate limited | Wait a minute, or use the Sample invoices panel. | "That limit protects the shared free quota." |

## Recording checklist

- [ ] Five minutes at most, with no slides. The happy path and at least one edge case are required.
- [ ] Record at 1080p with the browser filling the screen.
- [ ] Check that the audio is clear in the first ten seconds.
- [ ] Upload to Loom or similar, then open the link in a private window to confirm that it plays.

## Submission

Send your hiring coordinator two links on Day 7:

1. The live application, with the access password if you set one.
2. The demo video.
