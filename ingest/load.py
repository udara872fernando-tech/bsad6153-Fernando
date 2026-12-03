import json
import os
import sys
import psycopg2
from dotenv import load_dotenv


def normalize_position(pos):
    if not pos:
        return None
    return str(pos).strip().upper()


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


def _get_trigger():
    return "schedule" if os.environ.get("GITHUB_EVENT_NAME") == "schedule" else "manual"


def _record_failure_in_sync_runs(run_id, error_message, active_conn=None):
    if run_id is None:
        return

    trimmed_error = (error_message or "")[:4000]
    sql = """
        UPDATE sync_runs
        SET finished_at = NOW(),
            status = 'failed',
            error_message = %s
        WHERE run_id = %s;
    """

    if active_conn is not None:
        try:
            active_conn.rollback()
            with active_conn.cursor() as err_cur:
                err_cur.execute(sql, (trimmed_error, run_id))
            active_conn.commit()
            return
        except Exception:
            try:
                active_conn.rollback()
            except Exception:
                pass

    fallback_conn = None
    try:
        fallback_conn = get_db_connection()
        with fallback_conn.cursor() as err_cur:
            err_cur.execute(sql, (trimmed_error, run_id))
        fallback_conn.commit()
    except Exception:
        pass
    finally:
        if fallback_conn is not None:
            fallback_conn.close()


def main():
    conn = None
    cur = None
    run_id = None
    records_fetched = 0

    try:
        conn = get_db_connection()
        cur = conn.cursor()

        trigger = _get_trigger()
        cur.execute(
            """
            INSERT INTO sync_runs (started_at, status, trigger, records_fetched, records_inserted, records_updated, error_message)
            VALUES (NOW(), 'partial', %s, 0, 0, 0, NULL)
            RETURNING run_id;
            """,
            (trigger,),
        )
        run_id = cur.fetchone()[0]
        conn.commit()

        # --- 1. LOAD PLAYERS (UPSERT on player_id when changed) ---
        print("Loading players...")
        players_path = os.path.join("data", "raw", "players.json")
        if os.path.exists(players_path):
            with open(players_path, "r", encoding="utf-8") as f:
                players_data = json.load(f)

            records_fetched += len(players_data) if isinstance(players_data, dict) else 0

            player_records = []
            for p_id, p in players_data.items():
                if p.get("active") is True:
                    player_records.append((
                        str(p_id),
                        p.get("first_name"),
                        p.get("last_name"),
                        normalize_position(p.get("position")),
                        p.get("team"),
                        json.dumps(p),
                    ))

            insert_players_sql = """
                INSERT INTO players (player_id, first_name, last_name, position, team, raw)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (player_id)
                DO UPDATE SET
                    first_name = EXCLUDED.first_name,
                    last_name = EXCLUDED.last_name,
                    position = EXCLUDED.position,
                    team = EXCLUDED.team,
                    raw = EXCLUDED.raw
                WHERE
                    players.first_name IS DISTINCT FROM EXCLUDED.first_name
                    OR players.last_name IS DISTINCT FROM EXCLUDED.last_name
                    OR players.position IS DISTINCT FROM EXCLUDED.position
                    OR players.team IS DISTINCT FROM EXCLUDED.team
                    OR players.raw IS DISTINCT FROM EXCLUDED.raw;
            """

            batch_size = 500
            for i in range(0, len(player_records), batch_size):
                batch = player_records[i : i + batch_size]
                cur.executemany(insert_players_sql, batch)
                conn.commit()

            print(f"Processed {len(player_records)} active players (UPSERT complete).")

        # --- 2. LOAD ROSTERS (UPSERT on roster_id when changed) ---
        print("Loading rosters...")
        rosters_path = os.path.join("data", "raw", "rosters.json")
        if os.path.exists(rosters_path):
            with open(rosters_path, "r", encoding="utf-8") as f:
                rosters_data = json.load(f)

            records_fetched += len(rosters_data) if isinstance(rosters_data, list) else 0

            roster_records = []
            for r in rosters_data:
                settings = r.get("settings", {}) or {}
                roster_records.append((
                    r.get("roster_id"),
                    r.get("league_id"),
                    r.get("owner_id"),
                    settings.get("wins", 0),
                    settings.get("losses", 0),
                    json.dumps(r),
                ))

            insert_rosters_sql = """
                INSERT INTO rosters (roster_id, league_id, owner_id, wins, losses, raw)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (roster_id)
                DO UPDATE SET
                    league_id = EXCLUDED.league_id,
                    owner_id = EXCLUDED.owner_id,
                    wins = EXCLUDED.wins,
                    losses = EXCLUDED.losses,
                    raw = EXCLUDED.raw
                WHERE
                    rosters.league_id IS DISTINCT FROM EXCLUDED.league_id
                    OR rosters.owner_id IS DISTINCT FROM EXCLUDED.owner_id
                    OR rosters.wins IS DISTINCT FROM EXCLUDED.wins
                    OR rosters.losses IS DISTINCT FROM EXCLUDED.losses
                    OR rosters.raw IS DISTINCT FROM EXCLUDED.raw;
            """
            cur.executemany(insert_rosters_sql, roster_records)
            conn.commit()
            print(f"Processed {len(roster_records)} rosters (UPSERT complete).")

        # --- 3. LOAD PLAYER STATS (UPSERT on player_id, week, season) ---
        print("Loading player stats...")
        stats_path = os.path.join("data", "raw", "player_stats.json")
        if os.path.exists(stats_path):
            with open(stats_path, "r", encoding="utf-8") as f:
                stats_data = json.load(f)

            records_fetched += len(stats_data) if isinstance(stats_data, list) else 0

            stat_records = []
            for s in stats_data:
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

            insert_stats_sql = """
                INSERT INTO player_stats (player_id, week, season, points, raw)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (player_id, week, season)
                DO UPDATE SET
                    points = EXCLUDED.points,
                    raw = EXCLUDED.raw;
            """
            cur.executemany(insert_stats_sql, stat_records)
            conn.commit()
            print(f"Processed {len(stat_records)} player stats (UPSERT complete).")

        cur.execute(
            """
            UPDATE sync_runs
            SET finished_at = NOW(),
                status = 'success',
                records_fetched = %s,
                error_message = NULL
            WHERE run_id = %s;
            """,
            (records_fetched, run_id),
        )
        conn.commit()

        print("Data loading completed successfully without duplicates!")

    except Exception as e:
        _record_failure_in_sync_runs(run_id, str(e), active_conn=conn)
        print(f"Error loading data: {e}", file=sys.stderr)
        raise

    finally:
        if cur is not None:
            cur.close()
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    main()