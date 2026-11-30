import glob
import json
import os
import sys
from datetime import datetime, timezone
import psycopg2
from dotenv import load_dotenv

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL")


def get_connection():
    if not DATABASE_URL:
        raise ValueError("DATABASE_URL environment variable is not set.")
    return psycopg2.connect(DATABASE_URL)


def get_season_from_state():
    state_path = os.path.join("data", "raw", "state_nfl.json")
    if os.path.exists(state_path):
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                state = json.load(f)
            if isinstance(state, dict) and state.get("season"):
                return int(state["season"])
        except Exception:
            pass
    return datetime.now(timezone.utc).year


def load_data():
    conn = None
    cur = None
    trigger = os.getenv("SYNC_TRIGGER", "manual").strip().lower()
    if trigger not in ("schedule", "manual"):
        trigger = "manual"

    started_at = datetime.now(timezone.utc)
    records_fetched = 0
    records_inserted = 0
    records_updated = 0
    had_errors = False
    error_messages = []

    try:
        conn = get_connection()
        cur = conn.cursor()
        season = get_season_from_state()

        # --- 1. LOAD ACTIVE PLAYERS ---
        players_path = os.path.join("data", "raw", "players_all.json")
        if os.path.exists(players_path):
            print("Loading active players...")
            with open(players_path, "r", encoding="utf-8") as f:
                players_data = json.load(f)

            player_records = []
            for p_id, p in players_data.items():
                if isinstance(p, dict) and p.get("active") is True:
                    player_records.append((
                        str(p_id),
                        p.get("first_name"),
                        p.get("last_name"),
                        p.get("position"),
                        p.get("team"),
                        json.dumps(p),
                    ))

            records_fetched += len(player_records)

            upsert_players_sql = """
                INSERT INTO players (
                    player_id, first_name, last_name, position, team, raw, last_updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (player_id) DO UPDATE SET
                    first_name      = EXCLUDED.first_name,
                    last_name       = EXCLUDED.last_name,
                    position        = EXCLUDED.position,
                    team            = EXCLUDED.team,
                    raw             = EXCLUDED.raw,
                    last_updated_at = NOW()
                WHERE players.first_name IS DISTINCT FROM EXCLUDED.first_name
                   OR players.last_name  IS DISTINCT FROM EXCLUDED.last_name
                   OR players.position   IS DISTINCT FROM EXCLUDED.position
                   OR players.team       IS DISTINCT FROM EXCLUDED.team
                   OR players.raw        IS DISTINCT FROM EXCLUDED.raw
                RETURNING (xmax = 0) AS inserted;
            """

            p_inserted = 0
            p_updated = 0
            batch_size = 500
            for i in range(0, len(player_records), batch_size):
                batch = player_records[i : i + batch_size]
                for row in batch:
                    cur.execute(upsert_players_sql, row)
                    res = cur.fetchone()
                    if res is not None:
                        if res[0]:
                            p_inserted += 1
                        else:
                            p_updated += 1
                conn.commit()

            records_inserted += p_inserted
            records_updated += p_updated
            print(
                f"Players: {len(player_records)} fetched | "
                f"{p_inserted} inserted, {p_updated} updated"
            )
        else:
            print("Skipping players: data/raw/players_all.json not found.")

        # --- 2. LOAD ROSTERS (league_rosters.json from fetch.py, fallback rosters.json) ---
        rosters_path = os.path.join("data", "raw", "league_rosters.json")
        if not os.path.exists(rosters_path):
            rosters_path = os.path.join("data", "raw", "rosters.json")

        if os.path.exists(rosters_path):
            print(f"Loading rosters from {rosters_path}...")
            with open(rosters_path, "r", encoding="utf-8") as f:
                rosters_data = json.load(f)

            roster_records = []
            for r in rosters_data:
                settings = r.get("settings") or {}
                roster_records.append((
                    r.get("roster_id"),
                    r.get("league_id"),
                    r.get("owner_id"),
                    settings.get("wins", 0),
                    settings.get("losses", 0),
                    json.dumps(r),
                ))

            records_fetched += len(roster_records)

            upsert_rosters_sql = """
                INSERT INTO rosters (
                    roster_id, league_id, owner_id, wins, losses, raw, last_updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (roster_id) DO UPDATE SET
                    league_id       = EXCLUDED.league_id,
                    owner_id        = EXCLUDED.owner_id,
                    wins            = EXCLUDED.wins,
                    losses          = EXCLUDED.losses,
                    raw             = EXCLUDED.raw,
                    last_updated_at = NOW()
                WHERE rosters.league_id IS DISTINCT FROM EXCLUDED.league_id
                   OR rosters.owner_id  IS DISTINCT FROM EXCLUDED.owner_id
                   OR rosters.wins      IS DISTINCT FROM EXCLUDED.wins
                   OR rosters.losses    IS DISTINCT FROM EXCLUDED.losses
                   OR rosters.raw       IS DISTINCT FROM EXCLUDED.raw
                RETURNING (xmax = 0) AS inserted;
            """

            r_inserted = 0
            r_updated = 0
            for row in roster_records:
                cur.execute(upsert_rosters_sql, row)
                res = cur.fetchone()
                if res is not None:
                    if res[0]:
                        r_inserted += 1
                    else:
                        r_updated += 1
            conn.commit()

            records_inserted += r_inserted
            records_updated += r_updated
            print(
                f"Rosters: {len(roster_records)} fetched | "
                f"{r_inserted} inserted, {r_updated} updated"
            )
        else:
            print("Skipping rosters: no roster JSON file found in data/raw/.")

        # --- 3. LOAD WEEKLY PLAYER STATS FROM matchups_week_*.json ---
        matchup_files = sorted(glob.glob(os.path.join("data", "raw", "matchups_week_*.json")))
        stat_records = []

        for idx, m_path in enumerate(matchup_files, start=1):
            with open(m_path, "r", encoding="utf-8") as f:
                matchups = json.load(f)

            base_name = os.path.basename(m_path)
            week_num = idx
            parts = base_name.replace(".json", "").split("_")
            if parts and parts[-1].isdigit():
                week_num = int(parts[-1])

            for m in matchups:
                players_points = m.get("players_points") or {}
                for player_id, pts in players_points.items():
                    stat_records.append((
                        str(player_id),
                        int(week_num),
                        int(season),
                        pts,
                        json.dumps({
                            "roster_id": m.get("roster_id"),
                            "matchup_id": m.get("matchup_id"),
                            "player_id": str(player_id),
                            "points": pts,
                        }),
                    ))

        if stat_records:
            print(f"Loading weekly player stats from {len(matchup_files)} matchup file(s)...")
            records_fetched += len(stat_records)

            upsert_stats_sql = """
                INSERT INTO player_stats (
                    player_id, week, season, points, raw, last_updated_at
                )
                VALUES (%s, %s, %s, %s, %s, NOW())
                ON CONFLICT (player_id, week, season) DO UPDATE SET
                    points          = EXCLUDED.points,
                    raw             = EXCLUDED.raw,
                    last_updated_at = NOW()
                WHERE player_stats.points IS DISTINCT FROM EXCLUDED.points
                   OR player_stats.raw    IS DISTINCT FROM EXCLUDED.raw
                RETURNING (xmax = 0) AS inserted;
            """

            s_inserted = 0
            s_updated = 0
            for row in stat_records:
                cur.execute(upsert_stats_sql, row)
                res = cur.fetchone()
                if res is not None:
                    if res[0]:
                        s_inserted += 1
                    else:
                        s_updated += 1
            conn.commit()

            records_inserted += s_inserted
            records_updated += s_updated
            print(
                f"Player stats: {len(stat_records)} fetched | "
                f"{s_inserted} inserted, {s_updated} updated"
            )
        else:
            print("Skipping player stats: no matchups_week_*.json files found.")

        finished_at = datetime.now(timezone.utc)
        final_status = "partial" if had_errors else "success"
        err_text = "; ".join(error_messages) if error_messages else None

        cur.execute(
            """
            INSERT INTO sync_runs (
                started_at, finished_at, status,
                records_fetched, records_inserted, records_updated,
                error_message, trigger
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
            """,
            (
                started_at,
                finished_at,
                final_status,
                records_fetched,
                records_inserted,
                records_updated,
                err_text,
                trigger,
            ),
        )
        conn.commit()
        print(
            f"Sync run logged: status={final_status}, trigger={trigger}, "
            f"fetched={records_fetched}, inserted={records_inserted}, updated={records_updated}"
        )

    except Exception as e:
        if conn is not None:
            conn.rollback()
        finished_at = datetime.now(timezone.utc)
        err_msg = str(e)[:1000]
        print(f"Error loading data: {err_msg}", file=sys.stderr)

        try:
            if conn is None or conn.closed:
                conn = get_connection()
            with conn.cursor() as err_cur:
                err_cur.execute(
                    """
                    INSERT INTO sync_runs (
                        started_at, finished_at, status,
                        records_fetched, records_inserted, records_updated,
                        error_message, trigger
                    )
                    VALUES (%s, %s, 'failed', %s, %s, %s, %s, %s);
                    """,
                    (
                        started_at,
                        finished_at,
                        records_fetched,
                        records_inserted,
                        records_updated,
                        err_msg,
                        trigger,
                    ),
                )
            conn.commit()
        except Exception as log_err:
            print(f"Failed to record failed sync_run: {log_err}", file=sys.stderr)
        raise

    finally:
        if cur is not None:
            cur.close()
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    load_data()