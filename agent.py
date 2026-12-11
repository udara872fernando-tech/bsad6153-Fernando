import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

load_dotenv()

MAX_STEPS = 8
MAX_COST_USD = 0.10
MAX_SECONDS = 45.0

INPUT_COST_PER_1M = float(os.getenv("AGENT_INPUT_COST_PER_1M", "0.15"))
OUTPUT_COST_PER_1M = float(os.getenv("AGENT_OUTPUT_COST_PER_1M", "0.60"))


def get_agent_conn():
    raw_dsn = os.getenv("AGENT_DATABASE_URL") or os.getenv("DATABASE_URL")
    dsn = (raw_dsn or "").strip()
    if not dsn:
        raise RuntimeError("Missing AGENT_DATABASE_URL (or DATABASE_URL).")
    return psycopg.connect(dsn)


def get_llm_client() -> OpenAI:
    raw_key = os.getenv("OPENROUTER_API_KEY")
    api_key = (raw_key or "").strip()
    if not api_key:
        raise RuntimeError("Missing OPENROUTER_API_KEY.")
    return OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=api_key,
    )


# --- Read-only Agent Tools ---

def tool_get_recent_sync_runs(limit: int = 5) -> dict[str, Any]:
    safe_limit = max(1, min(int(limit), 20))
    with get_agent_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT run_id, started_at, finished_at, status,
                       records_fetched, records_inserted, records_updated,
                       error_message, trigger
                FROM sync_runs
                ORDER BY run_id DESC
                LIMIT %s
                """,
                (safe_limit,),
            )
            rows = [dict(r) for r in cur.fetchall()]
    return {"sync_runs": rows}


def tool_get_top_recent_players(limit: int = 10) -> dict[str, Any]:
    safe_limit = max(1, min(int(limit), 25))
    with get_agent_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT p.*, ps.*
                FROM player_stats ps
                JOIN players p ON p.player_id = ps.player_id
                ORDER BY ps.last_updated_at DESC NULLS LAST
                LIMIT %s
                """,
                (safe_limit,),
            )
            rows = [dict(r) for r in cur.fetchall()]
    return {"top_player_stats": rows}


def tool_get_roster_coverage(limit: int = 15) -> dict[str, Any]:
    safe_limit = max(1, min(int(limit), 50))
    with get_agent_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT
                    r.*,
                    COALESCE(
                        NULLIF(TRIM(COALESCE(p.first_name, '') || ' ' || COALESCE(p.last_name, '')), ''),
                        p.player_id::text
                    ) AS player_name,
                    p.position,
                    p.team
                FROM rosters r
                LEFT JOIN players p ON p.player_id = r.player_id
                ORDER BY r.last_updated_at DESC NULLS LAST
                LIMIT %s
                """,
                (safe_limit,),
            )
            rows = [dict(r) for r in cur.fetchall()]
    return {"rosters": rows}


TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "get_recent_sync_runs",
            "description": "Fetch recent data sync runs to check freshness, status, and counts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5}
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_top_recent_players",
            "description": "Fetch recently updated player stats joined with player metadata.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "minimum": 1, "maximum": 25, "default": 10}
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_roster_coverage",
            "description": "Fetch roster entries and associated player details.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 15}
                },
                "required": [],
            },
        },
    },
]

TOOL_DISPATCH = {
    "get_recent_sync_runs": tool_get_recent_sync_runs,
    "get_top_recent_players": tool_get_top_recent_players,
    "get_roster_coverage": tool_get_roster_coverage,
}


# --- Proposal Persistence (agent_writer inserts run_id, content, evidence; status defaults to 'pending') ---

def save_proposal(run_id: int, content: str, evidence: dict[str, Any]) -> int:
    with get_agent_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO agent_proposals (run_id, content, evidence)
                VALUES (%s, %s, %s)
                RETURNING proposal_id
                """,
                (run_id, content, Jsonb(evidence)),
            )
            row = cur.fetchone()
            return int(row[0])


def _create_run(goal: str) -> int:
    with get_agent_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO agent_runs (goal, status)
                VALUES (%s, 'running')
                RETURNING agent_run_id
                """,
                (goal,),
            )
            row = cur.fetchone()
            return int(row[0])


def _finalize_run(
    run_id: int,
    status: str,
    steps: list[dict[str, Any]],
    tokens_in: int,
    tokens_out: int,
    cost_usd: float,
) -> None:
    with get_agent_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE agent_runs
                SET status = %s,
                    finished_at = %s,
                    steps = %s,
                    tokens_in = %s,
                    tokens_out = %s,
                    cost_usd = %s
                WHERE agent_run_id = %s
                """,
                (
                    status,
                    datetime.now(timezone.utc),
                    Jsonb(steps),
                    tokens_in,
                    tokens_out,
                    round(cost_usd, 6),
                    run_id,
                ),
            )


def _estimate_cost(tokens_in: int, tokens_out: int) -> float:
    return (tokens_in / 1_000_000) * INPUT_COST_PER_1M + (
        tokens_out / 1_000_000
    ) * OUTPUT_COST_PER_1M


def run_agent(goal: str) -> dict[str, Any]:
    model = (
        os.getenv("OPENROUTER_MODEL")
        or os.getenv("LLM_MODEL")
        or "openai/gpt-4o-mini"
    ).strip()

    start_time = time.monotonic()
    steps_log: list[dict[str, Any]] = []
    tokens_in_total = 0
    tokens_out_total = 0
    cost_total = 0.0
    run_id: int | None = None

    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "You are a disciplined fantasy football data & scouting analyst. "
                "Inspect sync freshness and recent player/roster data using your tools. "
                "When finished, output a concise, actionable summary with up to 3 concrete "
                "scouting or data-review proposals grounded strictly in queried rows. "
                "Include a JSON block at the end formatted as:\n"
                '```json\n{"proposals": [{"content": "...", "evidence": {"notes": "..."}}]}\n```'
            ),
        },
        {"role": "user", "content": goal},
    ]

    try:
        client = get_llm_client()
        run_id = _create_run(goal)

        for step_num in range(1, MAX_STEPS + 1):
            elapsed = time.monotonic() - start_time
            if elapsed > MAX_SECONDS:
                _finalize_run(run_id, "stopped_limit", steps_log, tokens_in_total, tokens_out_total, cost_total)
                return {"run_id": run_id, "status": "stopped_limit", "reason": "timeout"}

            response = client.chat.completions.create(
                model=model,
                messages=messages,
                tools=TOOLS_SCHEMA,
                tool_choice="auto",
                temperature=0.2,
                max_tokens=1000,
            )

            usage = response.usage
            step_in = int(getattr(usage, "prompt_tokens", 0) or 0)
            step_out = int(getattr(usage, "completion_tokens", 0) or 0)
            step_cost = _estimate_cost(step_in, step_out)

            tokens_in_total += step_in
            tokens_out_total += step_out
            cost_total += step_cost

            if cost_total > MAX_COST_USD:
                steps_log.append({
                    "step": step_num,
                    "event": "cost_limit_exceeded",
                    "cost_usd": round(cost_total, 6),
                })
                _finalize_run(run_id, "stopped_limit", steps_log, tokens_in_total, tokens_out_total, cost_total)
                return {"run_id": run_id, "status": "stopped_limit", "reason": "cost_limit"}

            msg = response.choices[0].message
            tool_calls = msg.tool_calls or []

            if tool_calls:
                assistant_msg = {
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in tool_calls
                    ],
                }
                messages.append(assistant_msg)

                for tc in tool_calls:
                    fn_name = tc.function.name
                    raw_args = tc.function.arguments or "{}"
                    try:
                        parsed_args = json.loads(raw_args)
                    except json.JSONDecodeError:
                        parsed_args = {}

                    handler = TOOL_DISPATCH.get(fn_name)
                    if handler is None:
                        tool_result = {"error": f"Unknown tool: {fn_name}"}
                    else:
                        try:
                            tool_result = handler(**parsed_args)
                        except Exception as exc:
                            tool_result = {"error": str(exc)}

                    steps_log.append({
                        "step": step_num,
                        "tool": fn_name,
                        "args": parsed_args,
                        "elapsed_sec": round(time.monotonic() - start_time, 2),
                        "cost_usd": round(cost_total, 6),
                    })

                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(tool_result, default=str),
                    })
            else:
                final_text = msg.content or ""
                steps_log.append({
                    "step": step_num,
                    "event": "final_response",
                    "elapsed_sec": round(time.monotonic() - start_time, 2),
                    "cost_usd": round(cost_total, 6),
                })

                saved_ids = _extract_and_save_proposals(run_id, final_text)
                _finalize_run(run_id, "completed", steps_log, tokens_in_total, tokens_out_total, cost_total)
                return {
                    "run_id": run_id,
                    "status": "completed",
                    "proposal_ids": saved_ids,
                    "summary": final_text,
                    "tokens_in": tokens_in_total,
                    "tokens_out": tokens_out_total,
                    "cost_usd": round(cost_total, 6),
                }

        _finalize_run(run_id, "stopped_limit", steps_log, tokens_in_total, tokens_out_total, cost_total)
        return {"run_id": run_id, "status": "stopped_limit", "reason": "max_steps"}

    except Exception as exc:
        steps_log.append({
            "event": "error",
            "error": str(exc),
            "elapsed_sec": round(time.monotonic() - start_time, 2),
        })
        if run_id is not None:
            try:
                _finalize_run(run_id, "failed", steps_log, tokens_in_total, tokens_out_total, cost_total)
            except Exception:
                pass
        return {"run_id": run_id, "status": "failed", "error": str(exc)}


def _extract_and_save_proposals(run_id: int, text: str) -> list[int]:
    saved: list[int] = []
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if match:
        try:
            payload = json.loads(match.group(1))
            proposals = payload.get("proposals", [])[:3]
            for item in proposals:
                if isinstance(item, dict):
                    content = str(item.get("content", "")).strip()
                    evidence = item.get("evidence", {})
                    if not isinstance(evidence, dict):
                        evidence = {"value": evidence}
                    if content:
                        saved.append(save_proposal(run_id, content, evidence))
            if saved:
                return saved
        except json.JSONDecodeError:
            pass

    if text.strip():
        saved.append(save_proposal(run_id, text.strip()[:2000], {"source": "fallback_text"}))
    return saved