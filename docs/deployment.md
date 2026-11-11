# Deployment: the link you submit

The goal is one link that opens straight into a working app, at any hour, from any device,
for nothing. Four free services do it, and none needs a card.

**The rule for this project:** if any step asks for payment details or to enable billing,
stop. Use the local application instead.

## How it fits together

| Service | Job | Free-tier facts, checked 11 November 2026 |
|---|---|---|
| **Render Free** | Runs the app (one Docker container, frontend and API together) | No card needed. Sleeps after 15 minutes without visitors and takes about a minute to wake. 750 free hours a month. Temporary disk. |
| **Supabase Free** | One PostgreSQL database: every record **and** the uploaded PDFs | 500 MB. Pauses after about a week without database activity. |
| **UptimeRobot Free** | Visits the app every 5 minutes | Keeps Render awake and Supabase active, and emails you if the app goes down. |
| **Gemini API** | Reads invoices | Free on the Standard tier, which the app pins in code. |

Three decisions remove the usual ways a free demo link fails:

1. **Nothing lives on Render's disk.** PDFs are stored in the database (`STORAGE_BACKEND=database`),
   so a restart or redeploy loses nothing. Tested: the app restarted with its local disk wiped,
   and every invoice, PDF, preview and cached Gemini result was still there.
2. **The app never sleeps.** UptimeRobot calls `/api/health/deep` every 5 minutes. That counts as
   a visitor for Render, so there is no one-minute wake-up, and it runs a database query, so
   Supabase never pauses. Awake all month uses 720 to 744 of the 750 free hours, so keep no other
   free service in the same Render workspace.
3. **App and database sit in the same region: Singapore.** Each page runs several queries, and an
   Oregon server talking to an Indian database would make every click slow. `render.yaml` already
   says Singapore. Choose **Southeast Asia (Singapore)** in Supabase.

The link opens without a password. Cost cannot grow anyway: the free tier is pinned, and AI calls
(30 a day) and uploads are capped, with the labelled local parser taking over if the AI cap is
reached. To require a password instead, add `APP_ACCESS_PASSWORD` in Render's Environment
settings and send the password with the link.

## Step 1: Put the code on GitHub

1. Create a **private** repository on github.com, for example `invoiceai`, with no README.
2. From the project folder, connect it and push (Claude can run these for you):

```bash
git remote add origin https://github.com/YOUR-NAME/invoiceai.git
```

```bash
git push -u origin main
```

`.env`, `data/` and `.tools/` are git-ignored, so the API key never leaves your machine.

## Step 2: Create the database on Supabase

1. Sign in at https://supabase.com and create a new project on the **Free** plan.
   - **Region: Southeast Asia (Singapore).**
   - **Database password:** use letters and numbers only, so it needs no escaping in a URL. Save it.
2. When the project is ready, click **Connect**, choose **Session pooler**, and copy the URI.
   It looks like `postgresql://postgres.abcdefghij:[YOUR-PASSWORD]@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres`.
   Replace `[YOUR-PASSWORD]` with your password. Do **not** use the direct connection: it is
   IPv6 only and does not work from Render.

Nothing else is needed in Supabase: no storage bucket, no API keys. The app creates its own tables.

## Step 3: Deploy on Render

1. Sign in at https://render.com with GitHub. Allow it to see the `invoiceai` repository.
2. Choose **New**, then **Blueprint**, select the repository, and confirm. Render reads `render.yaml`.
3. It asks for two values:

| Variable | Value |
|---|---|
| `GEMINI_API_KEY` | Your Gemini key, the same as in your local `.env` |
| `DATABASE_URL` | The session pooler URI from Step 2, with your password in it |

4. Click **Apply**. The first build takes 5 to 10 minutes. When the log shows
   `started mode=hosted gemini=True`, the app is up and seeding its demo data, which takes a
   minute or two on a free instance.
5. Your link is shown at the top of the service page, for example `https://invoiceai.onrender.com`.
   If that name is taken, Render adds a suffix.

## Step 4: Keep it awake

1. Sign up at https://uptimerobot.com on the free plan.
2. **New monitor**: type **HTTP(s)**, URL `https://YOUR-APP.onrender.com/api/health/deep`,
   interval **5 minutes**, alerts to your email.
3. It should show **Up** within a few minutes.

## Step 5: Check it the way the reviewer will

Do this on your **phone on mobile data**, and in a **private window** on the laptop, so nothing
from your own session helps.

- [ ] The link opens in a couple of seconds, with no wake-up wait.
- [ ] The Overview shows **Start here** and a dashboard with 20 invoices.
- [ ] **Settings** shows PostgreSQL, documents **inside the database**, AI key configured, and no
      temporary-disk warning.
- [ ] **Upload → Sample invoices → Run** on **Happy path**: the pipeline runs live, *Who is reading*
      shows Gemini 3.6 Flash, and it ends **Approved**.
- [ ] **Run** on **Clean scan through OCR**: OCR completes, which proves Tesseract is in the image.
- [ ] Upload a PDF of your own choosing (synthetic) from the drop zone.
- [ ] **Upload a spreadsheet** with the sample client workbook, then run **Happy path** again: it
      goes to **Needs review** against the client's data.
- [ ] Refresh a finished run page: everything is rebuilt from stored events.

Then go to **Settings → Reset demo data**, so the reviewer starts clean, and submit the link.

## If something goes wrong

| What you see | Likely cause | Fix |
|---|---|---|
| The build fails | A build step on Render | Copy the end of the build log and ask Claude |
| `could not connect` or `password authentication failed` in the log | Wrong `DATABASE_URL` | Use the **Session pooler** URI, port 5432, with the real password |
| Settings says the AI key is not configured | `GEMINI_API_KEY` missing | Add it under the service's **Environment**, then redeploy |
| UptimeRobot shows **Down** with 503 | Supabase paused, or the database is unreachable | Open the Supabase dashboard and restore the project |
| The first visit takes a minute | The app had gone to sleep | Check that the UptimeRobot monitor is running |
| Stages appear all at once | A proxy buffered the live stream | Nothing: the page falls back to polling and shows the same result |

## Before the interview

- [ ] The day before: open the link on your phone, and check UptimeRobot shows 100% up.
- [ ] An hour before: run one sample, then **Reset demo data**.
- [ ] Keep the local app ready as a fallback: `make start`, and share your screen.

## Environment variables

`render.yaml` sets everything except the two secrets above. `.env.example` documents every
setting. Secrets live only in Render's Environment settings and in your local `.env`.
