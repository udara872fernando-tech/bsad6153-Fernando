"""
ingest/fetch.py  -  Pull raw data from the Sleeper API and save it as JSON.

What it fetches (all public, read-only Sleeper endpoints, base https://api.sleeper.app/v1):
1. /state/nfl                          -> current season + week
2. /players/nfl/trending/add|drop      -> who is being picked up / dropped
3. /players/nfl                        -> full player dictionary (~5 MB; at most once per day)
4. /league/<id>/rosters, /users, /matchups/<week>   (only if SLEEPER_LEAGUE_ID is set in .env)

Where files go:
  data/raw/     full raw responses + normalized load inputs (players.json, rosters.json, player_stats.json)
  data/sample/  a few records from each response (small; safe to commit so others see the shape)

Run:  python ingest/fetch.py
"""

import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

try:
    from dotenv import load_dotenv
    load_dotenv()  # reads .env so optional settings like SLEEPER_LEAGUE_ID are available
except ImportError:
    pass  # .env support is optional; the script still works without it

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
BASE_URL = "https://api.sleeper.app/v1"
ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
SAMPLE_DIR = ROOT / "data" / "sample"

# AUTHENTICATION / API KEY:
# Sleeper needs NO API key. No Authorization header is sent.
LEAGUE_ID = os.getenv("SLEEPER_LEAGUE_ID", "").strip()

# RATE LIMIT SETTINGS:
# Sleeper's rule: stay under 1000 calls per minute or risk an IP block.
# We pause 0.5 s between calls (max ~120/min), far below that limit.
SECONDS_BETWEEN_REQUESTS = 0.5
MAX_RETRIES = 4            # attempts per URL before giving up
TIMEOUT_SECONDS = 30
PLAYERS_MAX_AGE_HOURS = 24  # docs: call /players/nfl "once per day at most"
SAMPLE_SIZE = 5             # records kept per sample file

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("fetch")

# A run summary so the script can report what happened at the end.
summary = {"ok": [], "failed": [], "skipped": []}

session = requests.Session()
session.headers.update({"User-Agent": "bsad6153-fantasy-project (student)"})
_last_request_at = 0.0


# ---------------------------------------------------------------------------
# HTTP helper: polite pacing, retries, 429 handling
# ---------------------------------------------------------------------------
def get_json(path, params=None):
    """GET BASE_URL+path and return parsed JSON, or None if it ultimately fails.
    Never raises, so one bad endpoint cannot crash the whole run."""
    global _last_request_at, SECONDS_BETWEEN_REQUESTS
    url = f"{BASE_URL}{path}"

    for attempt in range(1, MAX_RETRIES + 1):
        wait = SECONDS_BETWEEN_REQUESTS - (time.monotonic() - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        _last_request_at = time.monotonic()

        try:
            resp = session.get(url, params=params, timeout=TIMEOUT_SECONDS)
        except requests.RequestException as exc:
            backoff = 2 ** attempt
            log.warning("%s -> network error (%s); retry %d/%d in %ds",
                        path, exc.__class__.__name__, attempt, MAX_RETRIES, backoff)
            time.sleep(backoff)
            continue

        if resp.status_code == 429:
            retry_after = resp.headers.get("Retry-After")
            backoff = int(retry_after) if retry_after and retry_after.isdigit() else 2 ** attempt
            SECONDS_BETWEEN_REQUESTS = min(SECONDS_BETWEEN_REQUESTS * 2, 10)
            log.warning("%s -> 429 Too Many Requests; sleeping %ds (attempt %d/%d), "
                        "pause between calls now %.1fs",
                        path, backoff, attempt, MAX_RETRIES, SECONDS_BETWEEN_REQUESTS)
            time.sleep(backoff)
            continue

        if resp.status_code >= 500:
            backoff = 2 ** attempt
            log.warning("%s -> HTTP %d; retry %d/%d in %ds",
                        path, resp.status_code, attempt, MAX_RETRIES, backoff)
            time.sleep(backoff)
            continue

        if resp.status_code != 200:
            log.error("%s -> HTTP %d (not retrying): %s",
                      path, resp.status_code, resp.text[:200])
            return None

        try:
            data = resp.json()
        except ValueError:
            log.error("%s -> response was not valid JSON", path)
            return None

        if data is None:
            log.error("%s -> API returned null (unknown ID or no data)", path)
            return None
        return data

    log.error("%s -> gave up after %d attempts", path, MAX_RETRIES)
    return None


# ---------------------------------------------------------------------------
# Saving
# ---------------------------------------------------------------------------
def save(name, data):
    """Write the full raw response to data/raw/ and a few records to data/sample/."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)

    raw_path = RAW_DIR / f"{name}.json"
    raw_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    if isinstance(data, list):
        sample = data[:SAMPLE_SIZE]
    elif isinstance(data, dict) and len(data) > SAMPLE_SIZE and name.startswith("players_all"):
        sample = dict(list(data.items())[:SAMPLE_SIZE])
    else:
        sample = data
    (SAMPLE_DIR / f"{name}.sample.json").write_text(json.dumps(sample, indent=2), encoding="utf-8")

    count = len(data) if isinstance(data, (list, dict)) else 1
    log.info("saved %-28s %6d records -> %s", name, count, raw_path.relative_to(ROOT))
    summary["ok"].append(f"{name} ({count})")


def fetch_and_save(name, path, params=None):
    data = get_json(path, params)
    if data is None:
        summary["failed"].append(name)
        return None
    save(name, data)
    return data


def _read_json_if_exists(path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        log.warning("could not parse %s: %s", path.name, exc)
        return None


# ---------------------------------------------------------------------------
# Build normalized files expected by ingest/load.py
# ---------------------------------------------------------------------------
def write_load_inputs(season_str, max_week):
    """Write players.json, rosters.json, and player_stats.json for ingest/load.py."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    # 1. players.json from players_all.json
    players_all = _read_json_if_exists(RAW_DIR / "players_all.json")
    if isinstance(players_all, dict):
        players_out_path = RAW_DIR / "players.json"
        players_out_path.write_text(json.dumps(players_all, indent=2), encoding="utf-8")
        log.info("saved %-28s %6d records -> %s",
                 "players", len(players_all), players_out_path.relative_to(ROOT))

    # 2. rosters.json from league_rosters.json
    league_rosters = _read_json_if_exists(RAW_DIR / "league_rosters.json")
    if isinstance(league_rosters, list):
        rosters_out_path = RAW_DIR / "rosters.json"
        rosters_out_path.write_text(json.dumps(league_rosters, indent=2), encoding="utf-8")
        log.info("saved %-28s %6d records -> %s",
                 "rosters", len(league_rosters), rosters_out_path.relative_to(ROOT))

    # 3. player_stats.json from weekly matchups_week_XX.json (players_points)
    season_int = int(str(season_str)[:4]) if str(season_str)[:4].isdigit() else datetime.now(timezone.utc).year
    stats_rows = []
    for wk in range(1, int(max_week) + 1):
        matchups = _read_json_if_exists(RAW_DIR / f"matchups_week_{wk:02d}.json")
        if not isinstance(matchups, list):
            continue
        for entry in matchups:
            if not isinstance(entry, dict):
                continue
            roster_id = entry.get("roster_id")
            matchup_id = entry.get("matchup_id")
            players_points = entry.get("players_points") or {}
            if not isinstance(players_points, dict):
                continue
            for pid, pts in players_points.items():
                if pts is None:
                    continue
                try:
                    points_val = float(pts)
                except (ValueError, TypeError):
                    continue
                stats_rows.append({
                    "player_id": str(pid),
                    "roster_id": roster_id,
                    "matchup_id": matchup_id,
                    "week": wk,
                    "season": season_int,
                    "points": points_val,
                })

    stats_out_path = RAW_DIR / "player_stats.json"
    stats_out_path.write_text(json.dumps(stats_rows, indent=2), encoding="utf-8")
    log.info("saved %-28s %6d records -> %s",
             "player_stats", len(stats_rows), stats_out_path.relative_to(ROOT))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    started = datetime.now(timezone.utc)
    log.info("Sleeper fetch started (no API key required)")

    # 1. Season/week. Missing fields fall back to safe defaults instead of crashing.
    state = fetch_and_save("state_nfl", "/state/nfl") or {}
    season = state.get("season") or str(started.year)
    week = _safe_week(state.get("week") or state.get("display_week") or 1)
    log.info("season=%s week=%s", season, week)

    # 2. Trending players.
    for kind in ("add", "drop"):
        fetch_and_save(f"trending_{kind}", f"/players/nfl/trending/{kind}",
                       params={"lookback_hours": 24, "limit": 50})

    # 3. Full player dictionary (~5 MB, one response, no paging). Call at most once/day.
    players_file = RAW_DIR / "players_all.json"
    age_h = (time.time() - players_file.stat().st_mtime) / 3600 if players_file.exists() else None
    if age_h is not None and age_h < PLAYERS_MAX_AGE_HOURS:
        log.info("players_all.json is %.1f h old; skipping (once-per-day rule)", age_h)
        summary["skipped"].append("players_all (cached < 24h)")
    else:
        players = fetch_and_save("players_all", "/players/nfl")
        if players:
            no_pos = sum(1 for p in players.values() if isinstance(p, dict) and not p.get("position"))
            if no_pos:
                log.warning("%d players have no 'position' field", no_pos)

    # 4. League data (optional).
    if not LEAGUE_ID:
        log.info("SLEEPER_LEAGUE_ID not set in .env; skipping league endpoints")
        summary["skipped"].append("league data (no SLEEPER_LEAGUE_ID)")
    else:
        fetch_and_save("league", f"/league/{LEAGUE_ID}")
        fetch_and_save("league_users", f"/league/{LEAGUE_ID}/users")
        rosters = fetch_and_save("league_rosters", f"/league/{LEAGUE_ID}/rosters") or []
        for r in rosters:
            if not r.get("owner_id"):
                log.warning("roster_id=%s has no owner_id (orphaned team)", r.get("roster_id", "?"))
        for wk in range(1, week + 1):
            fetch_and_save(f"matchups_week_{wk:02d}", f"/league/{LEAGUE_ID}/matchups/{wk}")

    # 5. Prepare normalized files for ingest/load.py
    write_load_inputs(season, week)

    # Report what happened.
    secs = (datetime.now(timezone.utc) - started).total_seconds()
    log.info("-" * 60)
    log.info("Done in %.1fs  |  ok: %d  failed: %d  skipped: %d",
             secs, len(summary["ok"]), len(summary["failed"]), len(summary["skipped"]))
    for label in ("failed", "skipped"):
        for item in summary[label]:
            log.info("  %s: %s", label, item)
    return 1 if summary["failed"] else 0


def _safe_week(val):
    try:
        wk = int(val)
        return wk if 1 <= wk <= 18 else 1
    except (ValueError, TypeError):
        return 1


if __name__ == "__main__":
    sys.exit(main())