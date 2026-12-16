# StanRobotix Scouting — Team 6622

Match scouting, pit scouting, analytics, pick list and drive-team briefings for FIRST Robotics Competition teams.
Works on phones (bottom tab bar, big touch targets, offline queue), tablets (icon rail) and computers (full sidebar).

- **Backend**: Flask 3, SQLAlchemy 2, Flask-Migrate (Alembic), PostgreSQL in production / SQLite locally
- **Frontend**: server-rendered Jinja templates, Tailwind (Play CDN), vanilla JS, Chart.js
- **Data**: The Blue Alliance API v3 (cached in the database), Statbotics, Cloudinary for photos

## Run it locally

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env          # then put a random SECRET_KEY in it
cd backend && flask --app app.py db upgrade && cd ..
python scripts/dev_seed.py    # optional: demo team 6622, fake event, sample data (SQLite only)
python backend/app.py         # http://localhost:5002
```

The seed script prints the demo accounts. Their shared password only works on your local SQLite database.

To create a real first admin on any database:

```bash
cd backend && flask --app app.py create-admin
```

## Environment variables

| Variable | Required | What it is |
| --- | --- | --- |
| `SECRET_KEY` | yes in production | Long random string that signs sessions. `python -c "import secrets; print(secrets.token_hex(32))"` |
| `DATABASE_URL` | yes in production | PostgreSQL URL (Supabase, Neon, Render…). Defaults to `data/scouting.db` |
| `TBA_API_KEY` | yes | Read key from thebluealliance.com/account |
| `CLOUDINARY_URL` | for photos | `cloudinary://key:secret@cloud` |
| `ALLOWED_ORIGINS` | optional | Extra origins allowed to call the API (comma separated), e.g. the Capacitor app |
| `SETUP_SECRET` | optional | Enables `/api/auth/setup-admin` for bootstrapping; remove it afterwards |
| `FLASK_ENV` | optional | `production` turns on secure cookies and HSTS |
| `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` | for push | Web Push keys: `cd backend && flask --app app.py vapid-keys` |
| `VAPID_SUBJECT` | for push | `mailto:` address push services can contact |
| `CRON_SECRET` | for push | Secret the scheduler sends to `/api/cron/notify` |

## Deploying (Vercel or Render)

1. Set the environment variables above in the hosting dashboard.
2. **Run the database migration against the production database before the new code goes live**:
   ```bash
   cd backend && DATABASE_URL="postgresql://…" flask --app app.py db upgrade
   ```
   Migration `0002` is safe on the existing database: it adds the new columns, fills them from existing data,
   drops the plain-text password column and invalidates old reset links.
3. Deploy. `vercel.json` sends every request to Flask; Render can use
   `gunicorn --chdir backend app:app`.

After a schema change: `flask --app app.py db migrate -m "what changed"`, review the file in
`backend/migrations/versions/`, then `db upgrade`.

## Scouting form per season

Admins open **Scouting form** to add their own questions to the match form (per phase: auto,
teleop, endgame) and the pit form: counters, 1–5 ratings, yes/no, multiple choice and short text.
For a new game, the built-in 2026 questions can be hidden and the points values changed; counters
and yes/no questions can be worth points too, so predictions and data quality keep working.
Answers are kept in `extra_json`, work offline and over QR, appear on team pages and get one column
each in the CSV export (`?year=`). “Start from the previous season” copies last year's form.

## English / French

The interface is available in English and French (button in the sidebar, the “More” menu, the
profile and the sign-in page). The choice is saved on the account; before signing in it follows
the browser language. Pages are translated on the server before they are sent and the browser
translates what scripts render later with the same dictionary, so nothing goes to an outside
service and team names and notes are never altered.

Strings live in `backend/i18n_fr.py` (exact strings, plus patterns such as `Saved {0} by {1}` for
text with numbers or names). After adding UI text, run `venv/bin/python scripts/i18n_audit.py`
against the dev database to list what is still English. Add `translate="no"` to an element to keep
its text as is.

## Notifications

Each member turns notifications on in **Profile → Notifications** (match lead time 3–15 min,
their assignments, our robot's matches, join requests for admins).

- Without extra setup, alerts arrive while the app is open or in a background tab.
- For alerts when the app is closed (Web Push), set the `VAPID_*` and `CRON_SECRET` variables, then
  have something call `GET /api/cron/notify` with `Authorization: Bearer $CRON_SECRET` every few minutes.
  `.github/workflows/notify-cron.yml` does it every 5 minutes once the repository secrets
  `APP_URL` and `CRON_SECRET` exist. On iPhone, Web Push only works after “Add to Home Screen”.

## Mobile app (Capacitor)

`capacitor.config.json` loads the deployed site. Replace `YOUR-DEPLOYMENT-URL` with your HTTPS URL,
add that origin to `ALLOWED_ORIGINS` if needed, then `npx cap sync`. The site is also an installable PWA:
on a phone, open it in the browser and choose “Add to Home Screen”.

## How scouting works at an event

1. An admin picks the event in **Admin hub → Event being scouted** (or leaves it on automatic).
2. **Assignments → Next 6 matches / All pits** spreads work across Stand Scouts and Pit Scouts,
   keeping binômes together and skipping our own robot.
3. Scouts open their assignment from the dashboard. Forms save a draft on the phone as they go.
   Without a connection, the report is kept on the phone and sent automatically when the signal comes back.
   It can also be shared as a QR code or a file, which an admin imports from **Analytics → Import**.
4. Strategy uses **Teams**, **Rankings**, **Analytics**, the **Pick list** and the **Match briefing**.

## Security notes

- Passwords are only stored hashed. Admins can't see passwords; they create a one-time reset link instead.
- Every scouting row belongs to the team that collected it; teams never see or change each other's data.
- Login, registration and team-join are rate limited. Cross-site POSTs are rejected.
- The old repository history contains a Blue Alliance API key and default passwords:
  rotate the TBA key and make sure no account still uses a published default password
  (those accounts are forced to change it at next login).

## Project layout

```
backend/
  app.py            Flask app, security headers, error pages, CLI
  models.py         Database models
  security.py       Sessions, decorators, rate limiting, password rules
  services.py       Shared queries and statistics (power score, team stats…)
  frc_api.py        The Blue Alliance / Statbotics client with caching
  routes/           Blueprints: pages, auth, admin, scouting, assignments, teams, analytics, picklist, briefing, pwa
  templates/        Jinja pages (all extend base.html)
  migrations/       Alembic migrations
frontend/shared/    app.css (design system), app.js (helpers, offline queue, translation runtime), field image
scripts/dev_seed.py Local demo data
```
