"""Public Streamlit app for BSAD 6153 (Milestone 5: Database-Grounded Chatbot).

Rules preserved:
- Connects ONLY as the read-only role (APP_DATABASE_URL), never as the owner.
- Chatbot sits behind sign-in (APP_PASSWORD) and enforces session & character limits.
    streamlit run app/streamlit_app.py

This starter works before anything is configured, so you can test it during Week 1 Setup.
You'll extend it with your AI agent: data views in Week 4, the chatbot in Week 5,
and the agent in Week 6. Read every change before you accept it.

Two rules this file follows, and yours must keep following:
- It connects ONLY as the read-only role (APP_DATABASE_URL), never as the owner.
- Anything that spends money (the chatbot) or acts (the agent) sits behind the sign-in.
"""

from __future__ import annotations

import hmac
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import psycopg
from psycopg.rows import dict_row
import requests
import streamlit as st
from dotenv import load_dotenv

from app.chatbot import MAX_MESSAGES_PER_SESSION, MAX_QUESTION_CHARS, run_chatbot

load_dotenv()

# Ensure project root is on sys.path so `import agent` works regardless of working directory.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent import run_agent  # noqa: E402

# Your Week 3 freshness guarantee: older data than this triggers a visible warning.
FRESHNESS_HOURS = float(os.environ.get("FRESHNESS_HOURS", "24"))
OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o-mini")

st.set_page_config(
    page_title="Scouting & Data Review Hub",
    page_icon=":bar_chart:",
)


def _get_reader_conn():
    dsn = os.environ.get("APP_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not dsn:
        raise RuntimeError("APP_DATABASE_URL is not configured.")
    return psycopg.connect(dsn, connect_timeout=10)



st.set_page_config(
    page_title="Scouting & Data Review Hub",
    page_icon=":bar_chart:",
)


st.set_page_config(
    page_title="Sleeper NFL Analytics & Grounded Assistant",
    page_icon=":bar_chart:",
)
def _get_reader_conn():
    dsn = os.environ.get("APP_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not dsn:
        raise RuntimeError("APP_DATABASE_URL is not configured.")
    return psycopg.connect(dsn, connect_timeout=10)


@st.cache_data(ttl=600)
def _query_latest_successful_sync():
    with psycopg.connect(os.environ["APP_DATABASE_URL"], connect_timeout=10) as conn:
        row = conn.execute(
            "SELECT MAX(finished_at) FROM sync_runs WHERE status = %s",
            ("success",),
        ).fetchone()
    return row[0]


def latest_successful_sync():
    """Return (finished_at, state)."""
    if not os.environ.get("APP_DATABASE_URL"):
        return None, "not_configured"
    try:
        return _query_latest_successful_sync(), "ok"
    except psycopg.errors.UndefinedTable:
        return None, "no_sync_runs"
    except psycopg.Error:
        return None, "db_error"


def freshness_banner():
    finished_at, state = latest_successful_sync()
    if state == "not_configured":
        st.info("Database not connected yet. Add APP_DATABASE_URL to your .env file.")
    elif state == "no_sync_runs":
        st.info("No sync history yet.")
    elif state == "db_error":
        st.warning("The data is unavailable right now. Please try again in a minute.")
    elif finished_at is None:
        st.warning("The data has never been synced successfully.")
    else:
        if finished_at.tzinfo is None:
            finished_at = finished_at.replace(tzinfo=timezone.utc)
        hours_old = (datetime.now(timezone.utc) - finished_at).total_seconds() / 3600
        message = f"Data last updated {finished_at:%Y-%m-%d %H:%M} UTC ({hours_old:.1f} hours ago)."
        if hours_old > FRESHNESS_HOURS:
            st.warning("This data may be out of date. " + message)
        else:
            st.success(message)


def signed_in() -> bool:
    """Password sign-in gate for the chatbot using APP_PASSWORD."""
def signed_in():
    """Simple password sign-in for the parts of the site that spend money or take actions."""
    if st.session_state.get("signed_in"):
        return True
    expected = os.environ.get("APP_PASSWORD", "")
    if not expected:
        st.info("Sign-in isn't set up yet. Add APP_PASSWORD to your environment.")
        return False
    with st.form("sign_in"):
        attempt = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in"):
            if hmac.compare_digest(attempt.encode(), expected.encode()):
                st.session_state["signed_in"] = True
                st.rerun()
            else:
                st.error("That password is incorrect.")
    return False


def _render_trace(trace_meta: dict) -> None:
    with st.expander("Show trace (tools, rows, tokens, cost, latency)"):
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Steps", trace_meta.get("steps_used", 0))
        c2.metric("Tokens (in/out)", f"{trace_meta.get('input_tokens', 0)}/{trace_meta.get('output_tokens', 0)}")
        c3.metric("Est. Cost", f"${trace_meta.get('cost_usd', 0.0):.6f}")
        c4.metric("Latency", f"{trace_meta.get('response_time_sec', 0.0):.2f}s")

        tool_calls = trace_meta.get("tool_calls", [])
        if not tool_calls:
            st.caption("No database tools called for this turn.")
            return

        for idx, tc in enumerate(tool_calls, start=1):
            st.markdown(
                f"**{idx}. `{tc['tool_name']}`** — rows: `{tc['row_count']}` | error: `{tc['is_error']}`"
            )
            st.code(json.dumps(tc.get("arguments", {}), default=str), language="json")
            if tc.get("record_ids"):
                st.caption(f"Record IDs: {tc['record_ids']}")
            if tc.get("preview"):
                st.caption(f"Preview: {tc['preview']}")


st.title("Sleeper NFL Analytics & Grounded Assistant")
st.caption(
    "Explore synced Sleeper players, rosters, weekly fantasy points, and sync freshness "
    "with tool-grounded answers and full execution traces."
)

freshness_banner()

@st.cache_data(ttl=300)
def _fetch_recent_syncs(limit: int = 10) -> list[dict]:
    with _get_reader_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT *
                FROM sync_runs
                ORDER BY 1 DESC
                LIMIT %s
                """,
                (limit,),
            )
            return [dict(r) for r in cur.fetchall()]


@st.cache_data(ttl=300)
def _fetch_players_sample(
    limit: int = 100,
    search: str = "",
    exclude_team_dst: bool = True,
) -> list[dict]:
    conditions = []
    params: list = []

    if exclude_team_dst:
        conditions.append("NOT (first_name = 'San Francisco' AND last_name = '49ers')")

    if search.strip():
        pattern = f"%{search.strip()}%"
        conditions.append("(first_name ILIKE %s OR last_name ILIKE %s)")
        params.extend([pattern, pattern])

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    params.append(limit)

    with _get_reader_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                f"""
                SELECT
                    first_name,
                    last_name
                FROM players
                {where_sql}
                ORDER BY last_name, first_name
                LIMIT %s
                """,
                params,
            )
            return [dict(r) for r in cur.fetchall()]


def render_data_views():
    """Week 4 read-only views answering core data-freshness and player questions."""
    tab1, tab2 = st.tabs(["Sync History", "Players Directory"])

    with tab1:
        st.caption("Question: How recent are the latest sync runs and did they finish cleanly?")
        try:
            rows = _fetch_recent_syncs()
            if rows:
                st.dataframe(rows, use_container_width=True)
            else:
                st.info("No sync runs recorded yet.")
        except psycopg.Error as exc:
            st.warning(f"Could not load sync history: {exc}")

    with tab2:
        st.caption("Question: Which players are currently available in the database?")
        col_search, col_limit, col_toggle = st.columns([2, 1, 1.5])
        with col_search:
            search_val = st.text_input(
                "Search name",
                placeholder="e.g., Wilson",
                key="player_search",
            )
        with col_limit:
            limit_val = st.selectbox("Rows to show", [50, 100, 250], index=1, key="player_limit")
        with col_toggle:
            hide_dst = st.checkbox("Hide San Francisco 49ers", value=True, key="hide_dst_toggle")

        try:
            rows = _fetch_players_sample(
                limit=limit_val,
                search=search_val,
                exclude_team_dst=hide_dst,
            )
            if rows:
                st.dataframe(rows, use_container_width=True)
            else:
                st.info("No matching players found.")
        except psycopg.Error as exc:
            st.warning(f"Could not load players: {exc}")


def _ask_assistant(question: str, context_summary: str) -> str:
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not configured.")

    response = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": OPENROUTER_MODEL,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a concise, read-only assistant for a scouting and data-review dashboard. "
                        "Answer questions clearly based on the provided app context without claiming to modify data. "
                        f"Current app context:\n{context_summary}"
                    ),
                },
                {"role": "user", "content": question},
            ],
            "temperature": 0.2,
        },
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()
    return data["choices"][0]["message"]["content"].strip()


def render_chatbot_section():
    """Week 5 read-only Q&A assistant gated behind sign-in."""
    st.subheader("Data & Scouting Q&A (Week 5)")
    st.caption("Ask a read-only question about data freshness, review workflow, or scouting concepts.")

    finished_at, state = latest_successful_sync()
    context_summary = (
        f"Latest successful sync state: {state}; finished_at: {finished_at}; "
        f"freshness threshold (hours): {FRESHNESS_HOURS}."
    )

    question = st.text_input(
        "Ask a question",
        placeholder="e.g., How should I decide whether to accept or reject a proposal?",
        key="week5_question",
    )
    if st.button("Ask assistant", key="ask_week5_btn"):
        if not question.strip():
            st.warning("Enter a question first.")
        else:
            try:
                with st.spinner("Thinking..."):
                    answer = _ask_assistant(question.strip(), context_summary)
                st.session_state["week5_last_answer"] = answer
            except Exception as exc:
                st.error(f"Assistant request failed: {exc}")

    if st.session_state.get("week5_last_answer"):
        st.markdown("**Assistant Response**")
        st.write(st.session_state["week5_last_answer"])


def _fetch_recent_agent_runs(limit: int = 5) -> list[dict]:
    with _get_reader_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT agent_run_id, started_at, finished_at, status, goal,
                       tokens_in, tokens_out, cost_usd, steps
                FROM agent_runs
                ORDER BY agent_run_id DESC
                LIMIT %s
                """,
                (limit,),
            )
            return [dict(r) for r in cur.fetchall()]


def _fetch_proposals(status_filter: str = "all", limit: int = 20) -> list[dict]:
    with _get_reader_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            if status_filter == "all":
                cur.execute(
                    """
                    SELECT proposal_id, run_id, created_at, content, evidence,
                           status, reviewed_at, reviewer_note
                    FROM agent_proposals
                    ORDER BY proposal_id DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
            else:
                cur.execute(
                    """
                    SELECT proposal_id, run_id, created_at, content, evidence,
                           status, reviewed_at, reviewer_note
                    FROM agent_proposals
                    WHERE status = %s
                    ORDER BY proposal_id DESC
                    LIMIT %s
                    """,
                    (status_filter, limit),
                )
            return [dict(r) for r in cur.fetchall()]


def _review_proposal(proposal_id: int, new_status: str, note: str) -> None:
    if new_status not in ("accepted", "rejected"):
        raise ValueError("Invalid review status.")
    with _get_reader_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE agent_proposals
                SET status = %s,
                    reviewed_at = %s,
                    reviewer_note = %s
                WHERE proposal_id = %s
                """,
                (new_status, datetime.now(timezone.utc), note.strip() or None, proposal_id),
            )


def render_agent_section():
    st.subheader("Scouting & Data-Review Agent (Week 6)")

    default_goal = (
        "Check recent sync freshness and inspect recent player stats and roster coverage. "
        "Propose up to 3 concrete, evidence-backed scouting or data-review actions."
    )
    goal = st.text_area("Agent goal", value=default_goal, height=80)

    if st.button("Run agent", type="primary"):
        if not os.environ.get("AGENT_DATABASE_URL"):
            st.error("AGENT_DATABASE_URL is not set in environment variables.")
        elif not os.environ.get("OPENROUTER_API_KEY"):
            st.error("OPENROUTER_API_KEY is not set in environment variables.")
        else:
            with st.spinner("Running bounded agent loop..."):
                result = run_agent(goal.strip() or default_goal)
            st.session_state["last_agent_result"] = result
            st.rerun()

    last_res = st.session_state.get("last_agent_result")
    if last_res:
        st.markdown("#### Latest Run Result")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Run ID", last_res.get("run_id", "—"))
        c2.metric("Status", last_res.get("status", "—"))
        c3.metric("Est. Cost (USD)", f"${float(last_res.get('cost_usd', 0.0)):.6f}")
        c4.metric("Saved Proposals", len(last_res.get("proposal_ids", [])))
        if last_res.get("summary"):
            with st.expander("Agent Summary & Raw Output"):
                st.markdown(last_res["summary"])
        if last_res.get("error"):
            st.error(last_res["error"])

    st.markdown("#### Recent Agent Runs")
    try:
        runs = _fetch_recent_agent_runs(limit=5)
        if runs:
            summary_rows = [
                {
                    "run_id": r["agent_run_id"],
                    "status": r["status"],
                    "tokens_in": r["tokens_in"],
                    "tokens_out": r["tokens_out"],
                    "cost_usd": float(r["cost_usd"] or 0),
                    "steps_count": len(r["steps"]) if isinstance(r["steps"], list) else 0,
                    "started_at": str(r["started_at"]),
                }
                for r in runs
            ]
            st.dataframe(summary_rows, use_container_width=True)
        else:
            st.info("No agent runs recorded yet.")
    except psycopg.Error as exc:
        st.warning(f"Could not load agent runs: {exc}")

    st.markdown("#### Proposal Review Queue")
    status_filter = st.selectbox("Filter proposals", ["pending", "accepted", "rejected", "all"])

    try:
        proposals = _fetch_proposals(status_filter=status_filter, limit=20)
        if not proposals:
            st.info(f"No {status_filter} proposals found.")
        for prop in proposals:
            pid = prop["proposal_id"]
            with st.container(border=True):
                st.write(
                    f"**Proposal #{pid}** (Run #{prop['run_id']}) — "
                    f"Status: `{prop['status']}`"
                )
                st.write(prop["content"])
                if prop.get("evidence"):
                    st.caption("Evidence")
                    st.json(prop["evidence"])

                if prop["status"] == "pending":
                    note_val = st.text_input(
                        "Reviewer note",
                        key=f"note_{pid}",
                        placeholder="Optional reason for accepting or rejecting...",
                    )
                    col_acc, col_rej = st.columns(2)
                    if col_acc.button("Accept", key=f"accept_{pid}"):
                        try:
                            _review_proposal(pid, "accepted", note_val)
                            st.success(f"Proposal #{pid} accepted.")
                            st.rerun()
                        except psycopg.Error as exc:
                            st.error(f"Failed to accept proposal: {exc}")
                    if col_rej.button("Reject", key=f"reject_{pid}"):
                        try:
                            _review_proposal(pid, "rejected", note_val)
                            st.info(f"Proposal #{pid} rejected.")
                            st.rerun()
                        except psycopg.Error as exc:
                            st.error(f"Failed to reject proposal: {exc}")
                else:
                    if prop.get("reviewed_at"):
                        st.caption(f"Reviewed at: {prop['reviewed_at']}")
                    if prop.get("reviewer_note"):
                        st.caption(f"Note: {prop['reviewer_note']}")
    except psycopg.Error as exc:
        st.warning(f"Could not load proposals: {exc}")


st.title("Scouting & Data Review Hub")
st.caption("Helps check data freshness, inspect player and sync records, and review agent scouting proposals.")

freshness_banner()

st.header("Data")
render_data_views()

st.header("Assistant")
if "chat_history" not in st.session_state:
    st.session_state["chat_history"] = []
if "user_turn_count" not in st.session_state:
    st.session_state["user_turn_count"] = 0

if signed_in():
    top_col1, top_col2, top_col3 = st.columns([2, 1, 1])
    top_col1.caption(
        f"Session turns: {st.session_state['user_turn_count']}/{MAX_MESSAGES_PER_SESSION} "
        f"(max {MAX_QUESTION_CHARS} chars/question)"
    )
    if top_col2.button("Clear chat"):
        st.session_state["chat_history"] = []
        st.session_state["user_turn_count"] = 0
        st.rerun()
    if top_col3.button("Sign out"):
    render_chatbot_section()
    st.divider()
    render_agent_section()
    if st.button("Sign out"):
        st.session_state["signed_in"] = False
        st.session_state["chat_history"] = []
        st.session_state["user_turn_count"] = 0
        st.rerun()

    for turn in st.session_state["chat_history"]:
        with st.chat_message(turn["role"]):
            st.markdown(turn["content"])
            if turn["role"] == "assistant" and turn.get("trace"):
                _render_trace(turn["trace"])

    prompt = st.chat_input("Ask about players, rosters, weekly stats, or sync freshness...")
    if prompt:
        current_turns = st.session_state["user_turn_count"]
        history_snapshot = list(st.session_state["chat_history"])

        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Querying read-only tools and grounding response..."):
                result = run_chatbot(
                    question=prompt,
                    session_messages_count=current_turns,
                    history=history_snapshot,
                )
            st.markdown(result.answer)
            trace_dict = {
                "steps_used": result.steps_used,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "total_tokens": result.total_tokens,
                "cost_usd": result.cost_usd,
                "response_time_sec": result.response_time_sec,
                "error_type": result.error_type,
                "tool_calls": [
                    {
                        "tool_name": t.tool_name,
                        "arguments": t.arguments,
                        "row_count": t.row_count,
                        "record_ids": t.record_ids,
                        "is_error": t.is_error,
                        "preview": t.preview,
                    }
                    for t in result.tool_calls
                ],
            }
            _render_trace(trace_dict)

        st.session_state["chat_history"].append({"role": "user", "content": prompt})
        st.session_state["chat_history"].append(
            {"role": "assistant", "content": result.answer, "trace": trace_dict}
        )
        if result.error_type != "max_session_messages":
            st.session_state["user_turn_count"] = current_turns + 1

with st.expander("About this site"):
    st.write(
        "A student project for BSAD 6153 AI Implementations at Newman University. "
        "Data comes from the Sleeper fantasy football API into PostgreSQL and is read "
        "through fixed, parameterized read-only tools (`app_reader`). On Render's free tier "
        "the site sleeps when idle, so the first visit can take about a minute."
        "Displays read-only sync and player data alongside human-reviewed scouting and "
        "data-review proposals. On Render's free tier the site sleeps when idle, "
        "so the first visit can take about a minute."
    )