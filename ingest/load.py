import json
import os
import sys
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
    records_inserted = 0
    records_updated = 0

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

            records_fetched += len(rosters_data) if isinstance(rosters_data, list) else 0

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

            records_fetched += len(stats_data) if isinstance(stats_data, list) else 0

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

        cur.execute(
            """
            UPDATE sync_runs
            SET finished_at = NOW(),
                status = 'success',
                records_fetched = %s,
                records_inserted = %s,
                records_updated = %s,
                error_message = NULL
            WHERE run_id = %s;
            """,
            (records_fetched, records_inserted, records_updated, run_id),
        )
        conn.commit()

        print(
            f"Data loading completed successfully without duplicates! "
            f"fetched={records_fetched}, inserted={records_inserted}, updated={records_updated}"
        )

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