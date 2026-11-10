# Deployment

The plan costs nothing: Render Free runs the application, and Supabase Free holds the
database and documents. These steps need your own accounts, so they are written for you to
follow.

**The rule for this project:** if any step asks for payment details or to enable billing,
stop. Use the local application instead.

## What each service does

| Service | Role | Free-tier facts, checked 6 November 2026 |
|---|---|---|
| Render Free | Runs the Docker container | Sleeps after 15 idle minutes, wakes in about a minute, 750 hours a month, temporary disk |
| Supabase Free | PostgreSQL and private PDF storage | 500 MB database, 1 GB files, pauses after a week idle |
| Gemini API | Reads invoices | Free on the Standard tier |

Render's own free Postgres is deleted after 30 days, which is why Supabase holds the data.

## Before you start

The code must be on GitHub. From the project folder:

```bash
git add -A
```

```bash
git status
```

Confirm that `.env`, `data/` and `.tools/` are **not** listed, then commit and push to a new
repository.

## Step 1: Create the Gemini key

1. Go to https://aistudio.google.com/apikey and create a key.
2. Do not enable billing.

Keep the key for Step 3. Locally, it goes in `.env` as `GEMINI_API_KEY`.

## Step 2: Create the Supabase project (recommended)

Skip this for a quick demo that resets when it sleeps.

1. Create a free project at https://supabase.com, and save the database password.
2. Open **Connect** and copy the **Session pooler** connection string. It uses port 5432 and a
   username like `postgres.yourproject`. Do not use the direct connection: it is IPv6 only and
   will not work from Render.
3. Open **Storage** and create a bucket called `invoices`. Keep it private.
4. Open **Project Settings**, then **API Keys**, and copy the project URL and a secret key.

## Step 3: Deploy to Render

1. Sign in at https://render.com with GitHub.
2. Choose **New**, then **Blueprint**, and select your repository. Render reads `render.yaml`.
3. Enter these values when asked:

| Variable | Value |
|---|---|
| `GEMINI_API_KEY` | From Step 1 |
| `APP_ACCESS_PASSWORD` | A password to give the interviewer. This protects your quota. |
| `DATABASE_URL` | The session pooler string, or leave empty for a temporary demo |
| `SUPABASE_URL` | Your project URL, or leave empty |
| `SUPABASE_SERVICE_KEY` | Your secret key, or leave empty |

4. If you use Supabase, also set `STORAGE_BACKEND` to `supabase`.
5. Wait for the first build, which takes several minutes.

## Step 4: Verify from outside

Do not call the link working until you have done this from a different network, for example
your phone with Wi-Fi off.

- [ ] The sign-in page appears, and the password works.
- [ ] The Overview shows data. The first visit may show **Preparing demo data**.
- [ ] Settings shows the right database, and has no temporary disk warning if you set up Supabase.
- [ ] A sample invoice runs live through all nine stages.
- [ ] A scanned sample completes, which proves Tesseract is in the image.
- [ ] A real upload works.

If stages appear all at once instead of one by one, a proxy is buffering the stream. The page
still shows the correct result, because it falls back to polling.

## Keeping the demo reliable

- Open the app an hour before the interview.
- Open the Supabase dashboard too, in case the project has paused.
- Use **Reset demo data** in Settings to rehearse from a clean state.

## The fallback

The complete application always runs locally with no accounts. If a hosted service fails, run
`make start` and share your screen, and tell your coordinator why.

## Environment variables

`.env.example` documents every setting. Secrets belong only in Render's environment or your
local `.env`.
