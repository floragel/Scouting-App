<p align="center">
  <img src="backend/static/brand/app-icon.svg" width="112" height="112" alt="StanRobotix Scouting logo">
</p>

<h1 align="center">StanRobotix Scouting</h1>

<p align="center">
  The scouting app of FRC team 6622 StanRobotix (Montréal).<br>
  Scouts fill in reports from the stands, and the strategy team uses them to rank robots, prepare matches and build the pick list.
</p>

<p align="center">
  <img src="docs/screenshots/dashboard.jpg" alt="Dashboard: next assignment, our next match with predicted win chance, BIOCORE kickoff countdown" width="900">
</p>

---

## Contents

- [What the app does](#what-the-app-does)
  - [In the stands: match scouting](#in-the-stands-match-scouting)
  - [In the pits: pit scouting](#in-the-pits-pit-scouting)
  - [In the strategy room](#in-the-strategy-room)
  - [For the drive team](#for-the-drive-team)
  - [For the scouting lead](#for-the-scouting-lead)
  - [Season rules and 2027](#season-rules-and-2027)
- [A competition day, step by step](#a-competition-day-step-by-step)
- [Phones, tablets and computers](#phones-tablets-and-computers)
- [Run it locally](#run-it-locally)
- [Configuration](#environment-variables) · [Deploying](#deploying-vercel-or-render) · [Season forms](#scouting-form-per-season) · [English / French](#english--french) · [Notifications](#notifications)
- [Security](#security-notes) · [Project layout](#project-layout)

---

## What the app does

Each team that signs up gets its own private workspace. Members join with the team number and an
admin approves them. Scouting data always belongs to the team that collected it, and other teams
never see it.

### In the stands: match scouting

<img src="docs/screenshots/mobile-match-scout.jpg" alt="Match scouting form on a phone, autonomous tab with field map" width="260" align="right">
<img src="docs/screenshots/mobile-match-scout-teleop.jpg" alt="Teleop tab with large counters and 1–5 ratings" width="260" align="right">

Each scout watches one robot per match. The form follows the match: **Auto**, **Teleop**, **End**.

- Tap where the robot starts, then draw its autonomous path on the field.
- Count FUEL with big buttons (+5, +10, +20 for fast cycles), and rate intake speed and shooting accuracy from 1 to 5.
- Record the climb level, tag what happened (played defense, broke down, lots of fouls…) and add a note.
- The report is saved on the phone as you go. With no network, it waits on the phone and is sent
  automatically when the signal comes back. It can also be passed to an admin as a **QR code**.

Scouts get their matches from **assignments** on the dashboard ("Watch 6948 on the red alliance in
Q17") and a reminder a few minutes before the match.

<br clear="right">

### In the pits: pit scouting

<img src="docs/screenshots/tablet-pit-scout.jpg" alt="Pit scouting form on a tablet" width="420" align="right">

Pit scouts interview each team: drivetrain, size, how it scores, how it climbs, what it does in
auto, plus a photo of the robot. A team's pit answers show up next to its match data everywhere
in the app.

<br clear="right">

### In the strategy room

<p align="center"><img src="docs/screenshots/analytics.jpg" alt="Analytics: top scorers chart and summary numbers" width="900"></p>

**Analytics** shows the top scorers (total, auto, power score), how consistent each team is, and a
side-by-side comparison of any teams.

<p align="center"><img src="docs/screenshots/analytics-heatmap.jpg" alt="Autonomous heatmap on the 2026 field" width="900"></p>

The **autonomous heatmap** draws every scouted start position and auto path on the field, for one
team or the whole event. It shows at a glance where a partner's auto will collide with ours.

<p align="center"><img src="docs/screenshots/team.jpg" alt="Team page with stats, radar chart, pit info and match history" width="900"></p>

Each **team page** gathers what we know about a robot: averages, a radar chart, climb rate,
pit interview, photo, every scouted match and notes, plus answers to this season's custom questions.

<table>
<tr>
<td width="50%"><img src="docs/screenshots/picklist.jpg" alt="Pick list with drag to reorder and live editors"></td>
<td width="50%"><img src="docs/screenshots/tablet-rankings.jpg" alt="Rankings on a tablet"></td>
</tr>
<tr>
<td>The <b>pick list</b> is sorted by power score, then reordered by dragging. Several admins can
edit it together: changes show up on every screen within seconds, and nobody overwrites anyone
else. <b>Alliance selection mode</b> greys out teams as they get picked.</td>
<td><b>Rankings</b> combine the official event standings (The Blue Alliance) with our own data,
and work on any screen size.</td>
</tr>
</table>

### For the drive team

<p align="center"><img src="docs/screenshots/briefing.jpg" alt="Match briefing with win chance and partner/opponent cards" width="900"></p>

The **match briefing** is what the drive team reads in the queue. It shows:

- our chance of winning, from our own scouting;
- the expected score of each alliance;
- for each robot: auto, teleop and climb, plus its strengths and weaknesses ("Reliable climb", "Inaccurate shooter").

Below it, the prediction for every match of the event. The model is scored on matches already
played, using only data from before each match, so you can see how much to trust it.

### For the scouting lead

<table>
<tr>
<td width="50%"><img src="docs/screenshots/quality.jpg" alt="Data quality page comparing official scores to scouted estimates"></td>
<td width="50%"><img src="docs/screenshots/scouts.jpg" alt="Scout leaderboard with podium and badges"></td>
</tr>
<tr>
<td><b>Data quality</b> compares each alliance's official score with what our three scouts reported.
Big gaps are flagged so the lead can recheck the video, and each scout gets an accuracy score.</td>
<td>The <b>scout leaderboard</b> keeps a long event fun: points per report, a bonus when reports
match the official scores, a podium and badges (Sharp eye, Pit crew, Path artist…).</td>
</tr>
</table>

<p align="center"><img src="docs/screenshots/season-form.jpg" alt="Scouting form editor" width="900"></p>

The **scouting form editor** adds questions to the match and pit forms without touching code:
counters, ratings, yes/no, choices or text. Counters and yes/no answers can be worth points, so
predictions and data quality also work for a new game. The **Admin hub** handles members, roles,
binômes, the event being scouted and assignments, which can be generated automatically for the
next matches.

### Season rules and 2027

<p align="center"><img src="docs/screenshots/season-2026.jpg" alt="2026 REBUILT rules page with the match timeline" width="900"></p>

**Season rules** summarises the 2026 game, REBUILT, for scouts:

- the match second by second, including which hub is active during each shift;
- the points table, ranking points, field, robot limits and penalties;
- what to watch from the stands.

<p align="center"><img src="docs/screenshots/season-2027.jpg" alt="2027 BIOCORE preview with kickoff countdown and season calendar" width="900"></p>

**2027 (BIOCORE)** is already in the season selector. Before the January 9, 2027 kickoff, its page
shows a countdown, the key dates up to the Houston championship, what is already confirmed
(SystemCore replaces the roboRIO, among others), the new regionals, and a checklist to get the
form ready on kickoff day. 2026 stays the default season until kickoff. Once the manual is out,
update `backend/seasons.py` and build the 2027 form in **Scouting form**.

---

## A competition day, step by step

1. **Before the event**: an admin picks the event in **Admin hub** (or leaves it on automatic). The teams and schedule come from The Blue Alliance.
2. **Assignments**: *Next 6 matches* spreads robots across stand scouts and keeps binômes together. *All pits* does the same for pit interviews. Our own robot is skipped.
3. **During matches**: scouts start their assignment from the dashboard and get a notification a few minutes before. Reports sent offline sync by themselves, and QR codes are imported from **Analytics → Import**.
4. **Between matches**: the lead checks **Data quality**, and the drive team reads the **Match briefing** for the next match.
5. **Saturday night**: strategy sorts the **Pick list** together, then uses alliance selection mode on Sunday.

## Phones, tablets and computers

<img src="docs/screenshots/mobile-dashboard.jpg" alt="Dashboard on a phone with the bottom tab bar" width="260" align="right">

The layout changes with the screen size:

- **Phones** get a bottom tab bar, 44 px or larger touch targets and big counters.
- **Tablets** get an icon rail.
- **Computers** get the full sidebar.

The site installs as an app ("Add to Home Screen"), keeps working offline after one visit, and has
light and dark themes. The interface is in **English and French**; a translation of the app
ships with it, not an outside service.

<br clear="right">

---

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
| `TBA_API_KEY` | yes | Read key from thebluealliance.com/account. 2027 events appear as soon as TBA publishes them |
| `CLOUDINARY_URL` | for photos | `cloudinary://key:secret@cloud` |
| `ALLOWED_ORIGINS` | optional | Extra origins allowed to call the API (comma separated), e.g. the Capacitor app |
| `SETUP_SECRET` | optional | Enables `/api/auth/setup-admin` for bootstrapping; remove it afterwards |
| `FLASK_ENV` | optional | `production` turns on secure cookies and HSTS |
| `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` | for push | Web Push keys: `cd backend && flask --app app.py vapid-keys` |
| `VAPID_SUBJECT` | for push | `mailto:` address push services can contact |
| `CRON_SECRET` | for push | Secret the scheduler sends to `/api/cron/notify` |

## Deploying (Vercel or Render)

1. Set the environment variables above in the hosting dashboard.
2. **Run the database migrations against the production database before the new code goes live**:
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

## Season data

`backend/seasons.py` holds the content of the **Season rules** page, in English and French, with
sources. A season with a future `kickoff` is shown as a preview: it appears in the season selector,
the dashboard counts down the last 60 days, and the default season stays the previous one until
kickoff. Check the official manual and Team Updates before relying on any number.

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
  services.py       Shared queries and statistics (power score, team stats, predictions…)
  seasons.py        Season rules content (2026 REBUILT, 2027 BIOCORE preview)
  season_config.py  Per-season custom questions and point values
  notifications.py  In-app and Web Push alerts
  i18n.py, i18n_fr.py  English/French translation
  frc_api.py        The Blue Alliance / Statbotics client with caching
  routes/           Blueprints: pages, auth, admin, scouting, assignments, teams, analytics, picklist, briefing, notify, pwa
  templates/        Jinja pages (all extend base.html)
  static/brand/     Logo (SVG) and app icons
  migrations/       Alembic migrations
frontend/shared/    app.css (design system), app.js (helpers, offline queue, translation runtime), field image
docs/screenshots/   Pictures used in this README
scripts/            dev_seed.py (demo data), i18n_audit.py (untranslated text)
```

## Credits

Built by FRC team 6622 StanRobotix. Match data from [The Blue Alliance](https://www.thebluealliance.com)
and [Statbotics](https://www.statbotics.io). Game rules summarised from the official
*FIRST* Robotics Competition game manual. *FIRST*®, REBUILT™ and BIOCORE™ are trademarks of *FIRST*.
The app logo was generated with Higgsfield (Recraft V4.1) and refined by hand.
