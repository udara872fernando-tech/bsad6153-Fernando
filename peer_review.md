# Peer Code Review — Justin (`JustinStudentAcct`) — Milestone 4

**Reviewer:** Udara Fernando  
**Target:** JustinStudentAcct Milestone 4 submission (TheMealDB ingestion, schema/permissions, and app spec)  
**Date:** 2026-12-10

---

## 1. AI First Pass & My Verdicts

| Area / Component (AI First Pass) | What the AI Flagged | My Verdict | Why |
| :--- | :--- | :--- | :--- |
| **1. Fetch & Sync Pipeline (`ingest/fetch.py`, `ingest/sync.py`)** | `fetch.py` writes timestamped `data/raw/themealdb_<ts>/recipes.json` and `summary.json`, while `sync.py` rejects runs if `skipped_records` is non-empty and records `partial` vs. `failed` in `sync_runs`. | **Accept with notes** | Retry/backoff, `Retry-After` handling, and `sync_runs` status tracking are solid, though rejecting the whole snapshot whenever a single record is skipped (`if not summary["complete"] or summary["skipped_records"]`) can block valid recipes over one malformed item. |
| **2. Snapshot Loader (`ingest/load.py`) vs. `sync.py`** | `load.py` inserts new `recipes` (`on conflict (meal_id) do nothing`) and only inserts ingredients/slots for `new_recipes`, whereas `sync.py` has its own `apply_snapshot` that updates changed `raw_payload` rows and reconciles slots. | **Revise** | Having two separate insert/upsert paths (`load.py` vs. `sync.py`) risks drift in validation, logging, and slot reconciliation if only one script is updated. |
| **3. Read-Only Access & Spec Alignment (`docs/schema.md`, `docs/app_spec.md`)** | `docs/schema.md` verifies `APP_DATABASE_URL` rejects `DELETE` and `INSERT` (`SQLSTATE 42501`), while `app_spec.md` sets an 8-day freshness warning threshold for a weekly sync. | **Accept** | The read-only permission check and `st.cache_data(ttl=600)` design fit the spec cleanly. |

---

## 2. Specific Review Comments

### Comment 1 (`Revise`): Duplicate Load/Upsert Logic Across `ingest/load.py` and `ingest/sync.py`
- **What I checked:** `ingest/load.py` (`insert_snapshot`) and `ingest/sync.py` (`apply_snapshot`).
- **Issue:** `load.py` skips existing `meal_id` rows (`on conflict (meal_id) do nothing`) and ignores `slots_by_meal` for existing recipes, while `sync.py` re-implements snapshot loading with `lock table public.recipes in share row exclusive mode`, `raw_payload` comparison, and `delete from public.recipe_ingredients` for removed slots.
- **Suggested fix:** Share one reusable snapshot-application helper between `load.py` and `sync.py` (or clearly document when each entry point should be used) so fixes to validation, `ingredients`, or `recipe_ingredients` cannot diverge.

### Comment 2 (`Revise`): Strict Rejection of Entire Snapshot When `skipped_records` Is Non-Empty
- **What I checked:** `ingest/sync.py` (`main`) and `ingest/fetch.py` (`collect`).
- **Issue:** In `collect()`, individual meals missing `idMeal`, `strMeal`, or `strInstructions` are skipped and logged to `summary["skipped_records"]`, yet `sync.py` treats `if not summary["complete"] or summary["skipped_records"]:` as a snapshot rejection—meaning one bad meal record can prevent all valid recipes in a snapshot from loading.
- **Suggested fix:** Decide whether a skipped record should fail the entire sync or be quarantined/reported while still loading valid records (or clearly document why zero tolerance is required).

### Comment 3 — Spotted Myself (`Revise`): `dateModified` Parsing & Missing Field Difference Between `fetch.py` and `read_snapshot`
- **What I checked:** `ingest/fetch.py` (`collect`) and `ingest/load.py` (`read_snapshot`).
- **What I found myself:** `fetch.py` only checks `("idMeal", "strMeal", "strInstructions")` before writing `recipes.json`, whereas `read_snapshot` in `load.py` also requires `strCategory` and `strCountry` and calls `datetime.fromisoformat(modified)`—which raises a `ValueError` if TheMealDB ever returns an unexpected date format or timezone offset (`if modified.tzinfo is not None: raise ValueError(...)`).
- **Why it matters:** A snapshot that passes `fetch.py` (`summary["complete"] == True`) can still fail during `read_snapshot` if a recipe lacks `strCategory`/`strCountry` or carries a timezone suffix on `dateModified`.
- **Suggested fix:** Align required-field checks across `fetch.py` and `read_snapshot`, and wrap/normalize `dateModified` parsing so unexpected formatting or offsets produce a clear validation message rather than an unhandled parse error.