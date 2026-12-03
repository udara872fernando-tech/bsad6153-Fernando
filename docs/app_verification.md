# App Verification Report (`docs/app_verification.md`)

## 1. Code Tour Audit (`docs/code_tour.md` vs. `app/streamlit_app.py`)
- **Audit legend:** `✓` = accurate against current `app/streamlit_app.py`; `✗` = inaccurate, off-line, or incomplete and noted/corrected.

| Claim / Section in `docs/code_tour.md` | Verdict | Verification & Fix Notes |
| --- | --- | --- |
| Connection via `APP_DATABASE_URL` (`L55`), `app_reader` role, and `conn.read_only = True` (`L56`) | ✓ | Confirmed `psycopg.connect(..., connect_timeout=10)` at L55 and `conn.read_only = True` at L56; no write SQL statements in `app/streamlit_app.py`. |
| Parameterized `%s` queries, tuple-to-list array conversion (`L54`), and `POSITION_EXPR` (`L47`) in `SQL_POSITIONS` (`L163`) / `SQL_BY_POSITION` (`L200`) | ✓ | Confirmed bound parameters in `run_query` and static `POSITION_EXPR` injection only. |
| `@st.cache_data(ttl=600)` (`L50`) and `freshness_banner()` (`L110–149`) avoiding `error_message` | ✓ | Confirmed 600s TTL, UTC age check against `FRESHNESS_HOURS` (`L29`), `failed`/`partial` warning on latest run, and no `error_message` selection. Upstream `ingest/load.py` `sync_runs` lifecycle logging was also fixed and verified (`run_id = 11`, `status = 'success'`). |
| Week range label formatting (`L296`) | ✗ | Line 296 had a garbled dash character instead of a clean en-dash (`–`). Fixed in `app/streamlit_app.py` so multi-week labels render cleanly. |
| Tab A (`L302–323`), Tab B (`L325–341`), Tab C (`L343–366`), and `UNKNOWN` mapping (`L47`) | ✓ | Confirmed row-uniqueness rationale, `UNKNOWN` normalization across sidebar/select/filter, and privacy exclusions (`owner_id`, `raw`, `error_message`). Note: Tab A omits total points because `player_stats` lacks `roster_id` without reading `raw`. |
| Error handling (`DataUnavailable`, `L42–43`, `L63–87`) and `About` expander (`L378–402`) | ✓ | Confirmed `psycopg.Error` mapping to `FRIENDLY` messages without leaking credentials or `error_message`; noted non-DB exceptions (e.g., invalid `FRESHNESS_HOURS` at `L29`) are not caught by `DataUnavailable`. |

---

## 2. Number Verification (UI vs. Reference SQL)
- **Current data scope:** `2024` and `2025` historical data are loaded (`2025` Weeks 1–4 at `160` rows per week); `2026` currently has Week 1 (`9,422` rows and `9,422` distinct `player_id` values, confirming no duplicate rows per player-week).

1. **Tab A — Top Rosters:**
    - **UI value:** Roster `4` (`8` wins, `7` losses).
    - **SQL query:** `SELECT roster_id, wins, losses FROM rosters ORDER BY wins DESC, losses ASC LIMIT 3;` -> `(4, 8, 7)`.
    - **Explanation:** Matches the `rosters` table ordering (`wins DESC, losses ASC`). Season/week filters do not apply to Tab A because `rosters` stores cumulative record rather than weekly roster points, and total points are not shown here.

2. **Tab B — Week-to-Week Scoring (`2026`, Week `1`):**
    - **UI value:** `9,422` stat rows, `12.98` average points, `24.00` max points.
    - **SQL query:** `SELECT COUNT(*), ROUND(AVG(points::numeric), 2), MAX(points) FROM player_stats WHERE season = '2026' AND week = 1;` -> `(9422, Decimal('12.98'), Decimal('24.00'))`.
    - **Explanation:** Matches `player_stats` for `2026` Week 1 with no join duplication; reflects only Week 1 because Weeks 2+ have not been backfilled yet.

3. **Tab C — Average Points by Position (`2026`, Week `1`):**
    - **UI value:** `QB` (`354` distinct players, `12.63` average points).
    - **SQL query:** `SELECT COALESCE(NULLIF(TRIM(p.position), ''), 'UNKNOWN') AS pos, COUNT(DISTINCT s.player_id), ROUND(AVG(s.points::numeric), 2) FROM player_stats s JOIN players p ON s.player_id = p.player_id WHERE s.season = '2026' AND s.week = 1 GROUP BY 1 ORDER BY 1;` -> `('QB', 354, Decimal('12.63'))`.
    - **Explanation:** Matches `player_stats` joined to `players` on `player_id` for `2026` Week 1. Blank/missing positions are grouped under `UNKNOWN`/`UNK` rather than dropped.

---

## 3. Read-Only & Environment Failure Verification
- **Write check under `app_reader`:** Running `UPDATE rosters SET wins = wins WHERE FALSE` over the `APP_DATABASE_URL` connection failed with `InsufficientPrivilege - permission denied for table rosters`, confirming database-level read-only enforcement alongside `conn.read_only = True`.
- **Empty `APP_DATABASE_URL` check:** Starting Streamlit with `$env:APP_DATABASE_URL=""` (without modifying `.env`, then clearing the shell variable) avoided exposing connection strings, credentials, or `error_message` details.

---

## 4. Peer Review Response (JustinStudentAcct)
- **Partner comment (#1 — Scheduled sync filename mismatch & evidence):** Flagged that the fetcher writes `players_all.json`, `league_rosters.json`, and weekly matchup files while the loader looks for `players.json`, `rosters.json`, and `player_stats.json`, risking silent skips on scheduled runs, and suggested documenting evidence that a scheduled/sync run refreshed the dashboard tables and logged a successful run.
- **Action taken:** Verified and documented the `sync_runs` lifecycle fix (`run_id = 11`, `status = 'success'`) and checked `player_stats` counts (`2026` Week 1 vs. `2025` Weeks 1–4) in this verification report, while tracking the input filename alignment between fetcher and loader as a follow-up pipeline check before final merge.