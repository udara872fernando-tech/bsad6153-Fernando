# Code Tour: `app/streamlit_app.py` (Milestone 4)

A peer-review guide to the public Streamlit app. Read it next to the code: line numbers are for the current version (403 lines). The spec it implements is `docs/app_spec.md`.

**Read in this order:** the config constants (L26–35) → the database helpers (L38–93) → the freshness banner (L96–149) → the SQL (L152–215) → the page and tabs (L248–369) → About (L378+).

---

## 1. Database connection, read-only enforcement, parameterized SQL

**Where:** `_cached_query` (L50–60) and `run_query` (L63–75).

- **One connection string.** The only connection in the file is `psycopg.connect(os.environ["APP_DATABASE_URL"], connect_timeout=10)` (L55). Locally the URL comes from `.env` via `load_dotenv()`; on Render it comes from the service's environment settings (`render.yaml` sets `sync: false`, so it isn't stored in the repo). The URL logs in as **`app_reader`**, which `db/roles.sql` limits to `SELECT` on `players`, `rosters`, `player_stats` and `sync_runs`.
- **Read-only twice over.**
  1. The role itself can't write (`scripts/test_app_role.py` checks that an INSERT is rejected).
  2. `conn.read_only = True` (L56) makes every transaction on the connection `READ ONLY`, so a write would fail even with the wrong credentials.

  The file contains no INSERT, UPDATE, DELETE or DDL.
- **Fixed SQL, bound values.** All SQL is module-level constants named `SQL_*` (L101–215). Every value a visitor picks is passed as a `%s` parameter through `run_query(sql, params)`, and psycopg sends it separately from the SQL text.
  - Season, week range and roster limit are plain values.
  - The position list is sent as an array with `= ANY(%s)` (L212). `_cached_query` turns the tuple into a list so psycopg sends a Postgres array (L54).
- **Two f-strings to check:** `SQL_POSITIONS` (L163) and `SQL_BY_POSITION` (L200). They insert only the constant `POSITION_EXPR` (L47), once, when the module loads. No user text reaches them.
- **No connection details leak.** If `APP_DATABASE_URL` is unset, `run_query` raises `DataUnavailable("not_configured")` before trying to connect (L65–66). The URL is never printed, logged or shown.

**Reviewer checks:**
- Search the file for `.format(`, `%` string formatting and f-strings around `execute`: none should take user input.
- Count each query's `%s` placeholders against the values its caller passes.

## 2. Caching and the freshness / sync-status banner

**Caching (L50).**
- `@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)` with `CACHE_TTL_SECONDS = 600` (L31): 10 minutes, far shorter than the 6-hour sync in `.github/workflows/sync.yml` (L30).
- Results are cached by the pair (SQL text, parameters). Every filter combination gets its own entry, and the cache is shared by all visitors. That's fine here because all the data is public and the same for everyone.
- Streamlit caches only successful calls. A query that raised an error is retried on the next run, so a brief database outage doesn't stay on screen for 10 minutes.
- Trade-off: a new sync can take up to 10 minutes to appear.

**Freshness banner:** `freshness_banner()` (L110–149), called once near the top of the page (L254).

1. `SQL_LAST_SUCCESS` (L101) gets `MAX(finished_at)` from `sync_runs` where `status = %s` (passed `'success'`).
2. It works out how many hours old that is in UTC. If the database returns a time without a time zone, it's treated as UTC.
3. If that's **24 hours or less** (`FRESHNESS_HOURS`, L29, read from the environment, default 24), it shows a green `st.success` with the time and age. If it's **older**, it shows an `st.warning` that names the 24-hour freshness guarantee.
4. `SQL_LAST_RUN` (L102) reads the **most recent run of any status**. If that run was `failed` or `partial`, a second warning shows its status and time and says the page is using the last successful sync.
5. It returns a short "as of" string. The page turns it into `as_of_note` (L255), which every tab caption repeats.

Other cases:
- No successful sync at all: a warning saying the data has never been synced successfully.
- `sync_runs` missing: an info message.
- Database error: the standard friendly message.
- **✘ Upstream sync logging gap (`ingest/load.py` vs. `sync_runs`):**
  - **What went wrong:** `app/streamlit_app.py` accurately reads `sync_runs` to surface stale and failed sync banners, but `ingest/load.py` lacked write logic for `sync_runs`. Successful syncs left an earlier failed entry (`run_id = 10` from `2026-11-29`) as the latest row in Supabase, keeping warning banners active on the rendered app.
  - **How it was corrected:** Added `sync_runs` lifecycle logging in `ingest/load.py`—inserting `'partial'` with `trigger` (`'schedule'` or `'manual'`) at run start, updating `'success'` with `finished_at` on completion, and recording `'failed'` with `error_message` on exception—matching the schema `CHECK` constraints, then pushed to `main` and verified `run_id = 11` (`status = 'success'`) in Supabase and a clean green banner on Render[cite: 1, 2].

**Privacy:** the banner reads only `status`, `started_at` and `finished_at`. It never selects `error_message`, so a failed sync's internal error text can't reach the page.

## 3. Tabs, sidebar filters, UNKNOWN mapping, privacy guardrails

### Sidebar filters, all sent as SQL parameters (`render_views`, L258–294)

| Filter | Widget | Options come from | Used by |
|---|---|---|---|
| Season | `selectbox` | `SQL_SEASONS`: distinct `player_stats.season` | B, C (also bounds the week slider) |
| Weeks | `slider` (range) | `SQL_WEEK_BOUNDS`: min and max week for that season | B, C |
| Positions | `multiselect` | `SQL_POSITIONS`: distinct mapped positions that season | C |
| Rosters to show | `number_input` (1–50) | fixed range | A (`LIMIT %s`) |

Every option comes from the database or a fixed range; visitors never type free text. If a season has only one week, the slider is replaced by a note (L283–285).

### A. Top Rosters (SQL L175, UI L302–323)

- Reads **only `rosters`**: `roster_id`, `wins`, `losses`, and `wins + losses AS games_played`. It ranks by most wins, then fewest losses, then roster number (`LIMIT %s`), which matches golden question **Q06**.
- Shows a bar chart of wins and losses and a table.
- **Why there are no points here:** `player_stats` has no `roster_id` column. `ingest/load.py` stores stats by `(player_id, week, season)` only. Points therefore can't be attributed to rosters without reading the `raw` JSON, which is off-limits. The caption says the season and week filters don't apply to this tab.
  - This differs from Question A in `docs/app_spec.md`, which asks for total points.
  - It also means Query 1 in `db/queries.sql` fails against the live database. See the open items below.
- **No duplicated rows:** one table, and `roster_id` is its primary key.

### B. Week-to-Week Scoring (SQL L186, UI L325–341)

- From `player_stats` only: for each week in the chosen season and week range, `COUNT(*)` as `stat_rows`, plus the average, total and highest points (rounded `::numeric`).
- Shows a line chart of the weekly average and a table.
- `stat_rows` shows how many records each average is based on (golden Q05 and Q08).
- **No duplicated rows:** no join.

### C. Average Points by Position (SQL L200, UI L343–366)

- Joins `player_stats` to `players` on `player_id`, groups by the mapped position, and reports `COUNT(DISTINCT player_id)`, the number of stat rows, and the average points per game (golden Q07).
- **No duplicated rows:** `players.player_id` is the primary key, so each stat line matches at most one player.
- If no positions are selected, it shows "Pick at least one position" instead of running a query.

### UNKNOWN mapping (L47)

```sql
COALESCE(NULLIF(BTRIM(p.position, E' \t\r\n'), ''), 'UNKNOWN')