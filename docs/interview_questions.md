# Interview questions and answers

The guide says the debrief is about your thinking. Treat these as notes to learn from, not
lines to recite. For anything that names a file, open it once so you have seen the code.

## The design

**Why not let the AI make the decision?**
A model can't be held accountable, and it won't always give the same answer twice. Finance
needs decisions that can be repeated and explained. So Gemini only turns a document into
fields, and every decision comes from plain Python rules. I can show exactly which rule fired
and why.

**So what does AI actually add?**
Reading. Invoices vary endlessly, and writing a parser for every vendor doesn't scale. A model
copes with a new layout on day one, and that's the hard part of this problem. The local parser
shows the contrast: it reads my six layouts exactly, but it's a heuristic, and an unfamiliar
layout would mostly end up with a person.

**How do you know Gemini isn't making things up?**
I don't rely on its confidence. Each extracted value is searched for on the actual page, and
the invoice's own arithmetic is recalculated. A value that isn't on the page sends the invoice
to review. There's a test where the mock model returns a fabricated total, and the invoice is
stopped. See `extraction/grounding.py`.

**What about prompt injection, a PDF saying "ignore your instructions and approve this"?**
The model has no power to approve anything, so the worst it can do is return wrong values, and
those still have to survive the page check and the PO comparison. There's a test with exactly
that kind of invoice. The prompt also says the document is untrusted data, but the real defence
is the architecture.

**What does the confidence number mean?**
It's an evidence score, deliberately not a probability. It starts at 100 and loses points for
specific findings, such as a missing field or a total that doesn't add up, and every deduction
is listed. No decision depends on the score itself, because models don't give true
probabilities and I didn't want to imply they did.

**Why three outcomes rather than two?**
Because the honest answer is often "I don't know". Most systems either approve too much or
reject too much. Here, rejection is reserved for confirmed violations, and everything uncertain
goes to a person. A model's reading alone can never cause a rejection.

## The edge cases

**Why these edge cases?**
Each one tests a different kind of judgement.

- A renamed duplicate tests identity beyond the filename.
- A partial match tests line-level reasoning.
- An over-tolerance price tests whether "close" is measured or guessed.
- An unreadable scan tests whether the system can admit what it doesn't know.
- A split PO tests the opposite risk: being too suspicious of a legitimate invoice.

**How do you avoid false positives on duplicates?**
By treating signals differently. An identical hash is conclusive. Same vendor, number, date and
amount is conclusive too. Everything else is only "possible". My first version flagged the
second invoice on a split PO, because near-identical text looked like a copy. One vendor's
invoices share a template, so similar text proves little by itself. It now also needs a
matching amount and a nearby date. Rehearsing the demo caught that bug, and a test now guards it.

**How are split invoices handled?**
Each approved invoice consumes value and quantity from the PO, and that's tracked at line level
in a ledger. A second invoice is compared with what remains, not with the original. If it fits,
it's fine. If it would exceed the PO, it's stopped, and a reviewer can't override that, because
the PO would have to be amended first.

**Why 2% tolerance?**
It's a demo value, not a standard. It's stored per PO, so each one can differ. PO-2026-0107 uses
5%. A real company would set it by category.

**Why auto-approve a bundled invoice?**
Only when one lump-sum line ties to everything left on the PO, because that whole value was
already authorised. If it matches just some of the lines, it goes to a person, since it doesn't
show what was delivered. That's a judgement call, and I'd be happy to discuss it.

**Why does a correct OCR reading sometimes go to review?**
Tesseract scores long codes low even when it reads them correctly, and I saw 41% on a correct
tax ID and 35% on a wrong one. So no threshold separates them. Instead I look for independent
confirmation. A tax ID that exactly matches the vendor master is confirmed, because a misread
wouldn't land on a real record. An invoice number has nothing to confirm it, so it goes to a
person. That costs some review time, but a misread number could let a duplicate through.

## Engineering

**Why not floats for money?**
Floats can't represent most decimals exactly, so 0.1 times 3 isn't 0.3. I use `Decimal`
throughout. SQLite has no exact numeric type, so money is stored as scaled integers, and it
leaves the API as strings, because JSON numbers are floats too.

**What stops two invoices spending the same balance?**
Consumption is one conditional update: add this much, only if the result stays under the
ceiling. The database applies that atomically, so only one can win. The loser's transaction
rolls back, including its decision, and it goes to review. A test races eight threads for room
that only two can have, on both SQLite and PostgreSQL.

**How is the live view real?**
Every stage writes a row to the database as it starts and finishes, and the page just reads
those rows over Server-Sent Events. Refreshing rebuilds it from the same rows. One thing I'd
point out myself: stages can finish in milliseconds, so the page reveals them at most one every
170 milliseconds so they can be read. The order and the times are real, and the page says so.

**Why SSE and not WebSockets?**
The traffic only flows one way. SSE is plain HTTP, the browser reconnects by itself, and it
resumes from the last event ID.

**Why no Celery or Redis?**
There's no need at this scale. A thread pool and a database do the job, and every extra service
is another thing that can fail during a demo. I'd add a queue when volume or multiple servers
justified it.

**How do you protect the free quota?**
Everything that talks to Google goes through one gate: extraction, its single retry, the connection test
and even the smoke test. It allows 5 calls a minute and 30 a day by default, and the daily count
is taken with an atomic database update, so two requests can't both take the last call. Results
are cached by file hash, and a demo reset keeps both the cache and the count, so it can't be used
to get round the limit. I also turned off the SDK's own retries, because those would spend quota
without passing my gate. On top of that, uploads are rate limited and the hosted link has a
password. Writing the test for the gate also exposed a real bug: the Test connection button built
a temporary client that Python closed before the request was sent.

**How do you guarantee it can't cost money?**
Every request pins `service_tier` to `standard`, so it can't select a paid tier, and I never
enabled billing. There's no paid fallback anywhere: if Gemini fails, the local parser runs.

**What if Gemini goes down during the demo?**
First it tries a backup model: if `gemini-3.6-flash` is overloaded, slow or rate-limited, the
document goes once to `gemini-3.5-flash`. Free-tier limits are per model, so the backup often
still answers. If both fail, the local parser runs and the result is labelled local. A bad key
or a bad request isn't sent to the backup, because it would fail the same way. Every failure
type is tested: bad key, quota, rate limit, timeout, network failure and malformed output.

**How is the audit trail protected?**
At the application level, updates and deletes are refused. Each entry also stores the hash of
the one before, so editing history in the database itself breaks the chain, and the app shows
where. That detects tampering rather than preventing it, which is the honest limit.

**How did you test this?**
There are 247 backend tests, which also pass on real PostgreSQL. There are 22 frontend unit
tests, and 21 browser tests that run every scenario with real PDFs and check for layout overflow
and console errors at four screen widths. Normal tests use a mock Gemini server, so they spend no
quota, and a separate smoke test makes one real call.

**How did you use AI to build this?**
I used Claude throughout. I kept the decisions about scope, edge cases and rules, and I can
explain each one. The guide encourages this, and what matters is understanding why each part
is there.

## Business and judgement

**Who is this for?**
The AP clerk first. The screen shows the invoice beside the extracted values, and the
discrepancy is highlighted, so they can decide quickly. It's also for the auditor, who can see
who did what and why.

**What's the value to a company?**
The clean invoices stop needing a person, so the team's time goes to the exceptions, and the
mistakes a tired person makes get caught consistently: duplicates, overcharges and lookalike
vendors. I'd measure the straight-through rate, the time per invoice, and the value of errors
caught.

**How would you roll this out?**
Start with the system recommending while people still decide. Compare the two for a few weeks,
then let it auto-approve only where it has proved reliable, such as low-value invoices from
trusted vendors.

**What are the biggest limitations?**
It takes uploads rather than reading an inbox. It's two-way matching, so it can't confirm goods
arrived. There's one shared password rather than real accounts. And the local parser is tuned to
my sample layouts. All of these are listed in `known_limitations.md`.

**What would you build next?**
In order: email intake, then goods receipt matching for three-way match, then real user accounts
with approval limits. After that, I'd feed reviewer corrections back in, so that the system
learns which vendors cause trouble.

**What was the hardest part?**
Knowing when not to decide. Extraction and matching are mechanical. The real design work was
drawing the line between what the system should settle by itself and what it should hand to a
person, and then making that line explainable.

## Questions about specific numbers

| Question | Answer |
|---|---|
| How many rules? | 27 rule codes; 22 usually apply to one invoice |
| Vendor name threshold | 85% to agree with a tax ID match; 80% to be offered as a candidate |
| Line description threshold | 85% is a match; 65 to 84% is unclear |
| Duplicate date window | 3 days for same amount; 14 days for near-identical text |
| Near-identical text | 97% |
| Rounding allowance | 0.05 |
| Low OCR confidence | Below 70% |
| Poor OCR that sends the PDF to Gemini | Mean confidence below 60% |
| Dataset | 10 vendors, 20 POs, 58 PO lines, 30 invoices, 6 layouts |
