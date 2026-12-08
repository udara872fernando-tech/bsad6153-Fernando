import json
import os
import sys
from datetime import datetime, timezone
import psycopg2
from dotenv import load_dotenv

ALLOWED_POSITIONS = {
    "QB", "RB", "FB", "WR", "TE", "K", "P", "LS",
    "OL", "OT", "OG", "C", "DEF", "DL", "LB", "DB", "IDP", "UNK",
}


def normalize_position(pos):
    if not pos:
        return "UNK"
    cleaned = str(pos).strip().upper()
    if cleaned in ALLOWED_POSITIONS:
        return cleaned
    if cleaned in {"CB", "S", "FS", "SS"}:
        return "DB"
    if cleaned in {"DE", "DT", "NT"}:
        return "DL"
    if cleaned in {"MLB", "ILB", "OLB"}:
        return "LB"
    if cleaned in {"G", "T"}:
        return "OL"
    return "UNK"


def _parse_int(value):
    if value is None:
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def _parse_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def get_db_connection():
    load_dotenv()
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        raise RuntimeError("DATABASE_URL environment variable is not set.")
    return psycopg2.connect(db_url)


def _start_sync_run(cur, trigger="manual"):
    try:
        cur.execute(
            """
            INSERT INTO sync_runs (started_at, status, records_fetched, records_inserted, records_updated, trigger)
            VALUES (%s, 'partial', 0, 0, 0, %s)
            RETURNING run_id;
            """,
            (datetime.now(timezone.utc), trigger),
        )
        row = cur.fetchone()
        return row[0] if row else None
    except psycopg2.Error:
        cur.connection.rollback()
        return None


def _finish_sync_run(cur, run_id, status, fetched, inserted, updated, error_message=None):
    if run_id is None:
        return
    try:
        cur.execute(
            """
            UPDATE sync_runs
            SET finished_at = %s,
                status = %s,
                records_fetched = %s,
                records_inserted = %s,
                records_updated = %s,
                error_message = %s
            WHERE run_id = %s;
            """,
            (
                datetime.now(timezone.utc),
                status,
                fetched,
                inserted,
                updated,
                error_message,
                run_id,
            ),
        )
    except psycopg2.Error:
        cur.connection.rollback()


def main():
    conn = None
    cur = None
    run_id = None
    trigger = os.environ.get("SYNC_TRIGGER", "manual").strip().lower()
    if trigger not in ("schedule", "manual"):
        trigger = "manual"

    records_fetched = 0
    records_inserted = 0
    records_updated = 0

    try:
        conn = get_db_connection()
        cur = conn.cursor()
        run_id = _start_sync_run(cur, trigger=trigger)
        conn.commit()

        # --- 1. LOAD PLAYERS (UPSERT on player_id when changed) ---
        print("Loading players...")
        players_path = os.path.join("data", "raw", "players.json")
        if os.path.exists(players_path):
            with open(players_path, "r", encoding="utf-8") as f:
                players_data = json.load(f)

            player_records = []
            for p_id, p in players_data.items():
                if not isinstance(p, dict):
                    continue
                if p.get("active") is True:
                    player_records.append((
                        str(p_id),
                        p.get("first_name"),
                        p.get("last_name"),
                        normalize_position(p.get("position")),
                        p.get("team"),
                        json.dumps(p),
                    ))

            records_fetched += len(player_records)

            insert_players_sql = """
                INSERT INTO players (player_id, first_name, last_name, position, team, raw, last_updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (player_id)
                DO UPDATE SET
                    first_name = EXCLUDED.first_name,
                    last_name = EXCLUDED.last_name,
                    position = EXCLUDED.position,
                    team = EXCLUDED.team,
                    raw = EXCLUDED.raw,
                    last_updated_at = NOW()
                WHERE
                    players.first_name IS DISTINCT FROM EXCLUDED.first_name
                    OR players.last_name IS DISTINCT FROM EXCLUDED.last_name
                    OR players.position IS DISTINCT FROM EXCLUDED.position
                    OR players.team IS DISTINCT FROM EXCLUDED.team
                    OR players.raw IS DISTINCT FROM EXCLUDED.raw
                RETURNING (xmax = 0) AS inserted;
            """

            batch_size = 500
            for i in range(0, len(player_records), batch_size):
                batch = player_records[i : i + batch_size]
                for rec in batch:
                    cur.execute(insert_players_sql, rec)
                    out = cur.fetchone()
                    if out is not None:
                        if out[0]:
                            records_inserted += 1
                        else:
                            records_updated += 1
                conn.commit()

            print(f"Processed {len(player_records)} active players (UPSERT complete).")
        else:
            print(f"Skipping players: {players_path} not found.")

        # --- 2. LOAD ROSTERS (UPSERT on roster_id when changed) ---
        print("Loading rosters...")
        rosters_path = os.path.join("data", "raw", "rosters.json")
        if os.path.exists(rosters_path):
            with open(rosters_path, "r", encoding="utf-8") as f:
                rosters_data = json.load(f)

            roster_records = []
            for r in rosters_data:
                if not isinstance(r, dict):
                    continue
                settings = r.get("settings", {}) or {}
                owner_id = r.get("owner_id")
                if not owner_id:
                    owner_id = f"UNASSIGNED_{r.get('roster_id')}"
                roster_records.append((
                    r.get("roster_id"),
                    r.get("league_id"),
                    str(owner_id),
                    _parse_int(settings.get("wins")) or 0,
                    _parse_int(settings.get("losses")) or 0,
                    json.dumps(r),
                ))

            records_fetched += len(roster_records)

            insert_rosters_sql = """
                INSERT INTO rosters (roster_id, league_id, owner_id, wins, losses, raw, last_updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (roster_id)
                DO UPDATE SET
                    league_id = EXCLUDED.league_id,
                    owner_id = EXCLUDED.owner_id,
                    wins = EXCLUDED.wins,
                    losses = EXCLUDED.losses,
                    raw = EXCLUDED.raw,
                    last_updated_at = NOW()
                WHERE
                    rosters.league_id IS DISTINCT FROM EXCLUDED.league_id
                    OR rosters.owner_id IS DISTINCT FROM EXCLUDED.owner_id
                    OR rosters.wins IS DISTINCT FROM EXCLUDED.wins
                    OR rosters.losses IS DISTINCT FROM EXCLUDED.losses
                    OR rosters.raw IS DISTINCT FROM EXCLUDED.raw
                RETURNING (xmax = 0) AS inserted;
            """

            for rec in roster_records:
                cur.execute(insert_rosters_sql, rec)
                out = cur.fetchone()
                if out is not None:
                    if out[0]:
                        records_inserted += 1
                    else:
                        records_updated += 1
            conn.commit()
            print(f"Processed {len(roster_records)} rosters (UPSERT complete).")
        else:
            print(f"Skipping rosters: {rosters_path} not found.")

        # --- 3. LOAD PLAYER STATS (UPSERT on player_id, week, season when changed) ---
        print("Loading player stats...")
        stats_path = os.path.join("data", "raw", "player_stats.json")
        if os.path.exists(stats_path):
            with open(stats_path, "r", encoding="utf-8") as f:
                stats_data = json.load(f)

            stat_records = []
            for s in stats_data:
                if not isinstance(s, dict):
                    continue
                player_id = s.get("player_id")
                week = _parse_int(s.get("week"))
                season = _parse_int(s.get("season"))
                points = _parse_float(s.get("points"))

                if (
                    player_id is None
                    or week is None
                    or season is None
                    or points is None
                    or not (1 <= week <= 18)
                    or not (2020 <= season <= 2030)
                    or points < -10.0
                ):
                    continue

                stat_records.append((
                    str(player_id),
                    week,
                    season,
                    points,
                    json.dumps(s),
                ))

            records_fetched += len(stat_records)

            insert_stats_sql = """
                INSERT INTO player_stats (player_id, week, season, points, raw, last_updated_at)
                VALUES (%s, %s, %s, %s, %s, NOW())
                ON CONFLICT (player_id, week, season)
                DO UPDATE SET
                    points = EXCLUDED.points,
                    raw = EXCLUDED.raw,
                    last_updated_at = NOW()
                WHERE
                    player_stats.points IS DISTINCT FROM EXCLUDED.points
                    OR player_stats.raw IS DISTINCT FROM EXCLUDED.raw
                RETURNING (xmax = 0) AS inserted;
            """

            for rec in stat_records:
                cur.execute(insert_stats_sql, rec)
                out = cur.fetchone()
                if out is not None:
                    if out[0]:
                        records_inserted += 1
                    else:
                        records_updated += 1
            conn.commit()
            print(f"Processed {len(stat_records)} player stats (UPSERT complete).")
        else:
            print(f"Skipping player stats: {stats_path} not found.")

        _finish_sync_run(
            cur,
            run_id,
            "success",
            records_fetched,
            records_inserted,
            records_updated,
            None,
        )
        conn.commit()
        print(
            f"Data loading completed successfully! "
            f"fetched={records_fetched}, inserted={records_inserted}, updated={records_updated}"
        )

    except Exception as e:
        if conn is not None:
            conn.rollback()
            if cur is not None and run_id is not None:
                _finish_sync_run(
                    cur,
                    run_id,
                    "failed",
                    records_fetched,
                    records_inserted,
                    records_updated,
                    str(e)[:1000],
                )
                conn.commit()
        print(f"Error loading data: {e}", file=sys.stderr)
        raise

    finally:
        if cur is not None:
            cur.close()
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    main()