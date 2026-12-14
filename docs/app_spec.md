# App Specification — Milestone 4 (Fantasy Football Decision Site)

Written before any application code in `app/`. Sources: `db/schema.sql`, `db/queries.sql`, `evals/golden_questions.csv`, `docs/data_quality.md`.

## 1. Who the site is for
- **Primary user: me (Udara Fernando).** Once a week, before game lock, I use it to make start/sit, lineup and roster decisions for my Sleeper league. The site gives me numbers from my database so I don't have to piece them together from several apps. It **advises only**: I make every lineup, waiver and trade move myself in Sleeper.
- **Public visitor.** Someone opening the Render link should understand, without reading the code, that:
  - this is a student project showing *historical* fantasy points from one Sleeper league, synced from Sleeper's public API;
  - every number has an "as of" date (the latest successful `sync_runs.finished_at`) and may be out of date;
  - it is **not** a prediction, injury report or betting tool;
  - about 70.9% of players have no recorded NFL `team`, and 32 have no `position` (data quality report, 2026-11-22). The site shows these gaps rather than hiding them.

## 2. Questions the app must answer
Each answer comes from a fixed, reviewed SELECT query and is checked against the reference SQL.

| # | Question | Source query | Golden check |
|---|---|---|---|
| A | **Which rosters are performing best?** Total fantasy points with wins and losses, highest first. | `queries.sql` Query 1 | Q06 (wins/losses), Q04 (top scores) |
| B | **How has league scoring changed week to week?** Average, total and highest points per week, plus the number of stat rows behind each week. | `queries.sql` Query 5 | Q05, Q08 |
| C | **Which positions score the most per game?** Average points by position. Missing positions appear as `UNKNOWN`; they are never dropped. | `queries.sql` Query 3 | Q07 |

**The app must decline, and explain why,** when asked for the questions marked `should_decline`:
- Q13: NFL team rankings (team data is mostly missing).
- Q14: next week's scores (there is no forecasting model).
- Q15: passing yards or completion percentage (only fantasy points are stored).

## 3. How it connects
- The app reads one connection string, from the `APP_DATABASE_URL` environment variable only. It comes from `.env` locally and from Render's environment settings when deployed. The string is never written in code, config files, logs or the page.
- That URL logs in as **`app_reader`**. Per `db/roles.sql`, this role has `SELECT` only, on `players`, `rosters`, `player_stats` and `sync_runs`.
- The app **never writes**. It sends only the fixed SELECT queries above, never SQL that a user typed. Any user input, such as a week number or position, is passed as a bound parameter. If `APP_DATABASE_URL` is missing or the database can't be reached, the page shows a short, friendly message and keeps working.

## 4. What it must never do
- **Never expose secrets:** database URLs or passwords, `APP_PASSWORD`, or API keys. That covers the page, logs, error messages, screenshots and Git history.
- **Never show raw stack traces** or database error text to visitors. Full details go to server logs only, and only with secrets removed.
- **Never run write queries:** no `INSERT`, `UPDATE`, `DELETE`, DDL, or anything else that changes data. Never connect as the owner role or the agent role.
- **Never show restricted data from Milestone 1:**
  - league members' identities (Sleeper `owner_id`/`user_id` and anything from `league_users`); rosters appear by `roster_id` only;
  - the stored `raw` JSON payloads;
  - `sync_runs.error_message` (the site shows only status and time);
  - local `data/raw` files.
- **Never act in Sleeper:** no lineup changes, add/drops, waiver claims or trades.
- **Never make up numbers:** no fabricated stats, teams or positions, and no predictions.

## 5. Definition of done
The milestone is done when:
- the deployed site loads and answers questions A, B and C with numbers that match the reference SQL, each shown with an "as of" sync date;
- it politely declines Q13–Q15;
- it shows missing team and position values honestly;
- it runs only as `app_reader`, through `APP_DATABASE_URL`;
- a test write from the app's connection is rejected;
- turning off the database or removing the URL produces a friendly message, not a crash;
- searching the repo and the live page finds no secrets, stack traces or restricted data;
- I can use it for a real weekly lineup decision in under 5 minutes, down from a 15–20 minute baseline.
