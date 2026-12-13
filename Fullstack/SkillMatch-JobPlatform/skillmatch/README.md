# SkillMatch — Smart Local Skill-Based Job Matching Platform for Blue Collar Workers

A full-stack web app connecting local blue-collar workers (electricians, plumbers,
drivers, cooks, painters, masons, etc.) with nearby employers, using a skill +
location matching engine.

**Stack:** Python (Flask) · SQL (SQLite) · HTML · CSS · JavaScript (vanilla, AJAX)

---

## Features

- **📱 Installable as a mobile app (PWA)** — once published online, anyone
  can open the site on their phone browser and tap "Add to Home Screen" /
  "Install app". It then opens full-screen with its own icon, exactly like
  a native app — **no Play Store, no $25 fee, no extra build step.**
- **Real-time, live updates — no page refresh needed:**
  - Employers see the applicant count and a toast notification the instant
    a worker applies
  - Workers see a toast + live status update the instant an employer
    accepts/rejects them
  - The public **Browse Jobs** page live-refreshes and toasts when any
    employer posts a new job
  - Built with plain Flask + Server-Sent Events (`/stream`) and the
    browser's native `EventSource` API — **no extra packages, no Node,
    no Socket.IO server needed.** Just `pip install -r requirements.txt`.
- Two account types: **Worker** and **Employer**, with secure password hashing
- Workers pick skills + years of experience from a seeded skill list (20 common
  blue-collar trades) and set their location
- Employers post jobs with title, description, location, pay rate/type, and
  required skills
- **Matching engine**: ranks jobs for a worker (and workers for a job) by skill
  overlap % plus a location-match bonus, shown as a live "% match" badge
- One-click **Apply** via AJAX (no page reload)
- Employer view of ranked applicants per job, with **Accept / Reject** actions
  updated live via AJAX
- **Live job search** (`/jobs`) — filters by keyword, location, and skill as you
  type, powered by a JSON API endpoint
- Application status tracking for workers ("pending / accepted / rejected")
- Responsive, clean UI (no external CSS framework — plain CSS)

---

## Project Structure

```
skillmatch/
├── app.py                 # Flask app: routes, auth, matching engine, APIs
├── schema.sql              # SQLite schema + seed data (skills list)
├── requirements.txt
├── templates/               # Jinja2 HTML templates
│   ├── base.html
│   ├── index.html
│   ├── register.html
│   ├── login.html
│   ├── worker_dashboard.html
│   ├── worker_profile.html
│   ├── employer_dashboard.html
│   ├── post_job.html
│   ├── job_applicants.html
│   ├── jobs.html
│   └── job_detail.html
└── static/
    ├── css/style.css
    └── js/script.js
```

---

## Setup & Run (VS Code or any terminal)

1. **Extract this zip** and open the `skillmatch` folder in VS Code.

2. **Create a virtual environment** (recommended):
   ```bash
   python -m venv venv
   # Windows:
   venv\Scripts\activate
   # macOS/Linux:
   source venv/bin/activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Run the app:**
   ```bash
   python app.py
   ```
   The first run automatically creates `skillmatch.db` (SQLite) from
   `schema.sql`, with 20 seeded blue-collar skills.

5. **Open your browser** at: `http://127.0.0.1:5000`

That's it — register as a Worker and an Employer (use two different browser
tabs / incognito to test both sides), post a job, and watch the match scores.

---

## Resetting the database

Delete `skillmatch.db` and re-run `python app.py` — it will be recreated
fresh from `schema.sql`.

---

## Notes for going to production

- Change `app.secret_key` in `app.py` to a long random value (e.g. via
  `os.environ.get("SECRET_KEY")`).
- Switch `app.run(debug=True, ...)` to `debug=False`, and run behind a proper
  WSGI server (e.g. `gunicorn app:app`) and a reverse proxy (Nginx).
- For real deployment/scale, swap SQLite for PostgreSQL/MySQL — the SQL in
  `schema.sql` and the queries in `app.py` are close to standard SQL and only
  need minor changes (placeholder style, `AUTOINCREMENT` → `SERIAL`, etc.).
- Add HTTPS, rate limiting on `/login` and `/api/apply`, and CSRF protection
  (e.g. Flask-WTF) before going live.
- The built-in real-time layer (SSE) already covers instant notifications;
  for very high concurrency in production, front it with a proper async
  WSGI server (e.g. `gunicorn -k gevent`) since long-lived `/stream`
  connections need a worker model that doesn't block on I/O.

## Installing as a mobile app (PWA)

Once the site is deployed and reachable over **HTTPS** (Render, Railway, etc.
give you HTTPS automatically), open the live URL on a phone:

- **Android (Chrome):** a banner appears, or open the menu (⋮) → "Add to
  Home screen" / "Install app".
- **iPhone (Safari):** tap the Share icon → "Add to Home Screen".

It then runs full-screen with its own icon and app name — no app store
involved. This won't work over plain `http://127.0.0.1:5000` (install
prompts require HTTPS), so publish it first (see above).

## Why it sometimes worked and sometimes didn't (fixed now)

If the app worked in the morning and broke by evening with errors like
`database disk image is malformed` or `no such table: users`, the cause was
the local `skillmatch.db` file, not the app's logic:

- **OneDrive-synced folders corrupt SQLite files.** If your project sits
  inside a folder like `OneDrive\Desktop\...`, OneDrive tries to sync the
  database file while Flask is still writing to it, which can corrupt it
  mid-write.
- **A crashed run can leave an empty, table-less database file behind.**
  The next run then fails with "no such table: users" because the file
  exists but was never fully initialized.

**Permanent fix — use one real, always-on database everywhere (recommended):**
See "Going public" below to get a free Neon PostgreSQL database, then create
a `.env` file (copy `.env.example` to `.env`, no code changes needed) with
your `DATABASE_URL` in it. From that point on, **every run — local or
published — uses the exact same permanent database automatically.** There
is no more local SQLite file to corrupt, and no environment variable to
re-type each session; `python app.py` reads `.env` on its own every time.

If you'd rather keep using the zero-setup local SQLite file (fine for quick
testing, just not rock-solid long-term): move the project folder **out of
OneDrive/Dropbox** entirely (e.g. `C:\Projects\skillmatch`), and if it ever
shows a database error again, simply delete `skillmatch.db` and restart —
the app rebuilds it automatically.

## Going public (recommended setup)

Local run needs only `pip install -r requirements.txt`. For a public site:

1. **Database (permanent, free):** create a free PostgreSQL database on
   [Neon](https://neon.tech) (or Supabase) and copy its connection string.
   Do **not** rely on Render's free Postgres: it expires after 30 days and
   is then deleted. SQLite on a free web host is wiped on every restart.
   **Use this same Neon database for local development too** — copy
   `.env.example` to `.env` in the project folder and paste the connection
   string in as `DATABASE_URL`. `python app.py` will pick it up
   automatically every time, with no SQLite file involved at all.
2. **Code:** upload the `skillmatch` folder to a GitHub repository.
3. **Web host (Render):** New > Web Service > pick the repo, then set
   - Build Command: `pip install -r requirements-prod.txt`
   - Start Command: `gunicorn --worker-class gthread --workers 1 --threads 100 -b 0.0.0.0:$PORT app:app`
   - Environment variables: `DATABASE_URL` = your Neon string,
     `SECRET_KEY` = a long random text.
4. Deploy. The tables are created automatically on first start and are
   never re-created after that, so data survives restarts and redeploys.

Notes: free Render web services sleep after ~15 minutes idle (first load
takes up to a minute); use a paid instance for always-on. Live updates are
held in memory, so run a single worker (as above). Before heavy public
use also add rate limiting and CSRF tokens (see production notes).
