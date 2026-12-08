"""Narrow, read-only database tools for the BSAD 6153 Milestone 5 chatbot.

Every tool:
- Connects ONLY via APP_DATABASE_URL (the read-only app_reader role).
- Runs fixed, parameterized SQL (zero model-written SQL).
- Validates inputs in Python before running any query.
- Caps returned rows (MAX_ROWS = 50) and returns record identifiers.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

import psycopg

MAX_ROWS = 50
FRESHNESS_HOURS = float(os.environ.get("FRESHNESS_HOURS", "24"))

VALID_STATS_MODES = {
    "top_scorers",
    "weekly_averages",
    "weekly_totals",
    "season_comparison",
    "top_weekly_players",
    "roster_standings",
}


def _get_readonly_url() -> str:
    url = os.environ.get("APP_DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("APP_DATABASE_URL is not configured.")
    return url


def _validate_limit(limit: Any, max_val: int = MAX_ROWS) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError(f"limit must be an integer between 1 and {max_val}.")
    if not 1 <= limit <= max_val:
        raise ValueError(f"limit must be between 1 and {max_val} (got {limit}).")
    return limit


def get_data_freshness(limit: int = 5) -> dict[str, Any]:
    """Read sync_runs to report data freshness, latest sync timestamps, and run history."""
    limit = _validate_limit(limit, max_val=20)
    with psycopg.connect(_get_readonly_url(), connect_timeout=10) as conn:
        rows = conn.execute(
            """
            SELECT run_id, started_at, finished_at, status,
                   records_fetched, records_inserted, records_updated, trigger
            FROM sync_runs
            ORDER BY started_at DESC
            LIMIT %s
            """,
            (limit,),
        ).fetchall()

        last_success_row = conn.execute(
            """
            SELECT run_id, finished_at
            FROM sync_runs
            WHERE status = %s AND finished_at IS NOT NULL
            ORDER BY finished_at DESC
            LIMIT 1
            """,
            ("success",),
        ).fetchone()

    runs = [
        {
            "run_id": r[0],
            "started_at": r[1].isoformat() if r[1] else None,
            "finished_at": r[2].isoformat() if r[2] else None,
            "status": r[3],
            "records_fetched": r[4],
            "records_inserted": r[5],
            "records_updated": r[6],
            "trigger": r[7],
        }
        for r in rows
    ]

    is_stale = True
    hours_since_last_success = None
    last_success_run_id = None
    last_success_at = None

    if last_success_row and last_success_row[1]:
        last_success_run_id = last_success_row[0]
        finished_at = last_success_row[1]
        if finished_at.tzinfo is None:
            finished_at = finished_at.replace(tzinfo=timezone.utc)
        last_success_at = finished_at.isoformat()
        hours_since_last_success = round(
            (datetime.now(timezone.utc) - finished_at).total_seconds() / 3600.0, 2
        )
        is_stale = hours_since_last_success > FRESHNESS_HOURS

    return {
        "freshness_threshold_hours": FRESHNESS_HOURS,
        "last_successful_run_id": last_success_run_id,
        "last_successful_finished_at": last_success_at,
        "hours_since_last_success": hours_since_last_success,
        "is_stale": is_stale,
        "recent_runs": runs,
        "record_ids": [r["run_id"] for r in runs],
    }


def get_league_overview(position: str | None = None) -> dict[str, Any]:
    """Return aggregate counts across players, rosters, player_stats, position groups, and missing teams."""
    clean_pos: str | None = None
    if position is not None and str(position).strip() != "":
        clean_pos = str(position).strip().upper()
        if clean_pos == "UNKNOWN":
            clean_pos = "UNK"
        if len(clean_pos) > 10 or not clean_pos.isalpha():
            raise ValueError(
                "position must be a short alphabetic code such as QB, RB, WR, TE, K, DEF, or UNK."
            )

    with psycopg.connect(_get_readonly_url(), connect_timeout=10) as conn:
        total_players = conn.execute("SELECT COUNT(*) FROM players").fetchone()[0]
        missing_team_count = conn.execute(
            "SELECT COUNT(*) FROM players WHERE team IS NULL"
        ).fetchone()[0]
        total_rosters = conn.execute("SELECT COUNT(*) FROM rosters").fetchone()[0]
        total_stat_rows = conn.execute("SELECT COUNT(*) FROM player_stats").fetchone()[0]

        if clean_pos:
            pos_rows = conn.execute(
                """
                SELECT COALESCE(position, 'UNK') AS pos, COUNT(*) AS cnt
                FROM players
                WHERE COALESCE(position, 'UNK') = %s
                GROUP BY COALESCE(position, 'UNK')
                ORDER BY cnt DESC
                """,
                (clean_pos,),
            ).fetchall()
        else:
            pos_rows = conn.execute(
                """
                SELECT COALESCE(position, 'UNK') AS pos, COUNT(*) AS cnt
                FROM players
                GROUP BY COALESCE(position, 'UNK')
                ORDER BY cnt DESC
                LIMIT %s
                """,
                (MAX_ROWS,),
            ).fetchall()

        sample_roster_ids = [
            r[0]
            for r in conn.execute(
                "SELECT roster_id FROM rosters ORDER BY roster_id LIMIT %s", (MAX_ROWS,)
            ).fetchall()
        ]

    position_breakdown = [{"position": r[0], "player_count": r[1]} for r in pos_rows]

    return {
        "total_players": total_players,
        "players_missing_team": missing_team_count,
        "missing_team_pct": round((missing_team_count / total_players) * 100, 2)
        if total_players
        else 0.0,
        "total_rosters": total_rosters,
        "total_player_stat_rows": total_stat_rows,
        "position_breakdown": position_breakdown,
        "roster_ids": sample_roster_ids,
    }


def lookup_players(
    player_id: str | None = None,
    name_query: str | None = None,
    position: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Look up specific players by player_id, partial name, or position (capped at 50 rows)."""
    limit = _validate_limit(limit, max_val=MAX_ROWS)

    clean_id = str(player_id).strip() if player_id is not None and str(player_id).strip() else None
    clean_name = str(name_query).strip() if name_query is not None and str(name_query).strip() else None
    clean_pos = (
        str(position).strip().upper()
        if position is not None and str(position).strip()
        else None
    )

    if clean_id and len(clean_id) > 64:
        raise ValueError("player_id must be 64 characters or fewer.")
    if clean_name and len(clean_name) > 80:
        raise ValueError("name_query must be 80 characters or fewer.")
    if clean_pos:
        if clean_pos == "UNKNOWN":
            clean_pos = "UNK"
        if len(clean_pos) > 10 or not clean_pos.isalpha():
            raise ValueError("position must be a short alphabetic position code.")

    clauses = []
    params: list[Any] = []
    if clean_id:
        clauses.append("player_id = %s")
        params.append(clean_id)
    if clean_name:
        clauses.append("(COALESCE(first_name, '') || ' ' || COALESCE(last_name, '')) ILIKE %s")
        params.append(f"%{clean_name}%")
    if clean_pos:
        clauses.append("COALESCE(position, 'UNK') = %s")
        params.append(clean_pos)

    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(limit)

    sql = f"""
        SELECT player_id, first_name, last_name, position, team
        FROM players
        {where_sql}
        ORDER BY player_id
        LIMIT %s
    """

    with psycopg.connect(_get_readonly_url(), connect_timeout=10) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()

    players = [
        {
            "player_id": r[0],
            "first_name": r[1],
            "last_name": r[2],
            "position": r[3],
            "team": r[4],
        }
        for r in rows
    ]
    return {
        "count": len(players),
        "players": players,
        "record_ids": [p["player_id"] for p in players],
    }


def get_player_stats_summary(
    mode: str,
    season: str | None = None,
    week: int | None = None,
    player_id: str | None = None,
    limit: int = 15,
) -> dict[str, Any]:
    """Run fixed, parameterized fantasy-point and roster-standing queries over player_stats and rosters."""
    if not isinstance(mode, str) or mode not in VALID_STATS_MODES:
        raise ValueError(f"mode must be one of: {sorted(VALID_STATS_MODES)}")
    limit = _validate_limit(limit, max_val=MAX_ROWS)

    clean_season: str | None = None
    if season is not None and str(season).strip() != "":
        clean_season = str(season).strip()
        if not clean_season.isdigit() or len(clean_season) != 4:
            raise ValueError("season must be a 4-digit year string such as '2024' or '2025'.")

    clean_week: int | None = None
    if week is not None:
        if isinstance(week, bool) or not isinstance(week, int) or not 1 <= week <= 22:
            raise ValueError("week must be an integer between 1 and 22.")
        clean_week = week

    clean_player_id: str | None = None
    if player_id is not None and str(player_id).strip() != "":
        clean_player_id = str(player_id).strip()
        if len(clean_player_id) > 64:
            raise ValueError("player_id must be 64 characters or fewer.")

    filters = []
    params: list[Any] = []
    if clean_season is not None:
        filters.append("ps.season = %s")
        params.append(clean_season)
    if clean_week is not None:
        filters.append("ps.week = %s")
        params.append(clean_week)
    if clean_player_id is not None:
        filters.append("ps.player_id = %s")
        params.append(clean_player_id)

    where_clause = ("WHERE " + " AND ".join(filters)) if filters else ""

    with psycopg.connect(_get_readonly_url(), connect_timeout=10) as conn:
        if mode == "top_scorers":
            sql = f"""
                SELECT ps.stat_id, ps.player_id, p.first_name, p.last_name, p.position, p.team,
                       ps.season, ps.week, ps.points
                FROM player_stats ps
                LEFT JOIN players p ON p.player_id = ps.player_id
                {where_clause}
                ORDER BY ps.points DESC NULLS LAST, ps.stat_id ASC
                LIMIT %s
            """
            rows = conn.execute(sql, tuple(params + [limit])).fetchall()
            records = [
                {
                    "stat_id": r[0],
                    "player_id": r[1],
                    "first_name": r[2],
                    "last_name": r[3],
                    "position": r[4],
                    "team": r[5],
                    "season": r[6],
                    "week": r[7],
                    "points": float(r[8]) if r[8] is not None else None,
                }
                for r in rows
            ]
            rec_ids = [r["stat_id"] for r in records]

        elif mode == "weekly_averages":
            sql = f"""
                SELECT ps.season, ps.week,
                       ROUND(AVG(ps.points)::numeric, 2) AS avg_points,
                       COUNT(*) AS stat_rows
                FROM player_stats ps
                {where_clause}
                GROUP BY ps.season, ps.week
                ORDER BY ps.season, ps.week
                LIMIT %s
            """
            rows = conn.execute(sql, tuple(params + [limit])).fetchall()
            records = [
                {
                    "season": r[0],
                    "week": r[1],
                    "avg_points": float(r[2]) if r[2] is not None else None,
                    "stat_rows": r[3],
                }
                for r in rows
            ]
            rec_ids = [f"{r['season']}-W{r['week']}" for r in records]

        elif mode == "weekly_totals":
            sql = f"""
                SELECT ps.season, ps.week,
                       ROUND(SUM(ps.points)::numeric, 2) AS total_points,
                       COUNT(*) AS stat_rows
                FROM player_stats ps
                {where_clause}
                GROUP BY ps.season, ps.week
                ORDER BY ps.season, ps.week
                LIMIT %s
            """
            rows = conn.execute(sql, tuple(params + [limit])).fetchall()
            records = [
                {
                    "season": r[0],
                    "week": r[1],
                    "total_points": float(r[2]) if r[2] is not None else None,
                    "stat_rows": r[3],
                }
                for r in rows
            ]
            rec_ids = [f"{r['season']}-W{r['week']}" for r in records]

        elif mode == "season_comparison":
            sql = f"""
                SELECT ps.season,
                       COUNT(*) AS stat_rows,
                       ROUND(SUM(ps.points)::numeric, 2) AS total_points,
                       ROUND(AVG(ps.points)::numeric, 2) AS avg_points
                FROM player_stats ps
                {where_clause}
                GROUP BY ps.season
                ORDER BY ps.season
                LIMIT %s
            """
            rows = conn.execute(sql, tuple(params + [limit])).fetchall()
            records = [
                {
                    "season": r[0],
                    "stat_rows": r[1],
                    "total_points": float(r[2]) if r[2] is not None else None,
                    "avg_points": float(r[3]) if r[3] is not None else None,
                }
                for r in rows
            ]
            rec_ids = [str(r["season"]) for r in records]

        elif mode == "top_weekly_players":
            sql = f"""
                SELECT ps.player_id, p.first_name, p.last_name, p.position,
                       ps.season, ps.week,
                       ROUND(SUM(ps.points)::numeric, 2) AS weekly_points
                FROM player_stats ps
                LEFT JOIN players p ON p.player_id = ps.player_id
                {where_clause}
                GROUP BY ps.player_id, p.first_name, p.last_name, p.position, ps.season, ps.week
                ORDER BY ps.season, ps.week, weekly_points DESC NULLS LAST
                LIMIT %s
            """
            rows = conn.execute(sql, tuple(params + [limit])).fetchall()
            records = [
                {
                    "player_id": r[0],
                    "first_name": r[1],
                    "last_name": r[2],
                    "position": r[3],
                    "season": r[4],
                    "week": r[5],
                    "weekly_points": float(r[6]) if r[6] is not None else None,
                }
                for r in rows
            ]
            rec_ids = [f"{r['player_id']}:{r['season']}-W{r['week']}" for r in records]

        else:  # roster_standings
            sql = """
                SELECT roster_id, league_id, owner_id, wins, losses
                FROM rosters
                ORDER BY wins DESC, losses ASC, roster_id ASC
                LIMIT %s
            """
            rows = conn.execute(sql, (limit,)).fetchall()
            records = [
                {
                    "roster_id": r[0],
                    "league_id": r[1],
                    "owner_id": r[2],
                    "wins": r[3],
                    "losses": r[4],
                }
                for r in rows
            ]
            rec_ids = [r["roster_id"] for r in records]

    return {
        "mode": mode,
        "count": len(records),
        "records": records,
        "record_ids": rec_ids,
    }


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_data_freshness",
            "description": (
                "Reads sync_runs to return the most recent data-sync runs (newest first), "
                "last successful sync timestamp, hours since last sync, whether data is stale, "
                "and fetched/inserted/updated row counts."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Number of recent sync runs to return (1 to 20). Default 5.",
                    }
                },
                "required": [],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_league_overview",
            "description": (
                "Returns aggregate counts from players, rosters, and player_stats, including "
                "total players, count and percentage of players missing an NFL team (team IS NULL), "
                "total rosters, total stat rows, and player counts grouped by position."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "position": {
                        "type": ["string", "null"],
                        "description": "Optional position code filter (e.g., QB, RB, WR, TE, K, DEF, UNK).",
                    }
                },
                "required": [],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_players",
            "description": (
                "Looks up individual player records in the players table by player_id, partial name, "
                "or position. Returns player_id, first_name, last_name, position, and team (which may be null)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "player_id": {
                        "type": ["string", "null"],
                        "description": "Exact Sleeper player_id string (e.g., '4046').",
                    },
                    "name_query": {
                        "type": ["string", "null"],
                        "description": "Partial player first or last name to search (case-insensitive).",
                    },
                    "position": {
                        "type": ["string", "null"],
                        "description": "Optional position code filter (e.g., QB, RB, WR, TE, K, DEF, UNK).",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum player rows to return (1 to 50). Default 10.",
                    },
                },
                "required": [],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_player_stats_summary",
            "description": (
                "Queries stored historical fantasy points in player_stats and fantasy league standings in rosters. "
                "Supported modes: "
                "'top_scorers' (highest single-week fantasy point rows), "
                "'weekly_averages' (average points and row count per season/week), "
                "'weekly_totals' (total points per season/week), "
                "'season_comparison' (row count, total points, and average points per season), "
                "'top_weekly_players' (weekly points grouped by player, season, and week), "
                "'roster_standings' (fantasy rosters ordered by wins and losses). "
                "Note: only stored fantasy points exist—no passing yards, completion %, or future predictions."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "mode": {
                        "type": "string",
                        "enum": sorted(VALID_STATS_MODES),
                        "description": "Summary query mode to run.",
                    },
                    "season": {
                        "type": ["string", "null"],
                        "description": "Optional 4-digit season year (e.g., '2024').",
                    },
                    "week": {
                        "type": ["integer", "null"],
                        "description": "Optional NFL week number (1 to 22).",
                    },
                    "player_id": {
                        "type": ["string", "null"],
                        "description": "Optional exact Sleeper player_id filter.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum rows to return (1 to 50). Default 15.",
                    },
                },
                "required": ["mode"],
                "additionalProperties": False,
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "get_data_freshness": get_data_freshness,
    "get_league_overview": get_league_overview,
    "lookup_players": lookup_players,
    "get_player_stats_summary": get_player_stats_summary,
}


def execute_tool(name: str, arguments: dict[str, Any]) -> tuple[str, int, list[Any], bool]:
    """Execute a registered tool safely and return (json_output, row_count, record_ids, is_error)."""
    fn = TOOL_FUNCTIONS.get(name)
    if fn is None:
        return json.dumps({"error": f"Unknown tool: {name}"}), 0, [], True
    if not isinstance(arguments, dict):
        return json.dumps({"error": "Tool arguments must be a JSON object."}), 0, [], True

    try:
        result = fn(**arguments)
        rec_ids = result.get("record_ids", []) if isinstance(result, dict) else []
        if isinstance(result, dict):
            if "records" in result:
                row_count = len(result["records"])
            elif "players" in result:
                row_count = len(result["players"])
            elif "recent_runs" in result:
                row_count = len(result["recent_runs"])
            elif "position_breakdown" in result:
                row_count = len(result["position_breakdown"])
            else:
                row_count = 1
        else:
            row_count = 1
        return json.dumps(result, default=str), row_count, rec_ids, False
    except (ValueError, TypeError) as exc:
        return json.dumps({"error": f"Invalid input: {exc}"}), 0, [], True
    except (RuntimeError, psycopg.Error):
        return json.dumps({"error": "The database is unavailable right now."}), 0, [], True