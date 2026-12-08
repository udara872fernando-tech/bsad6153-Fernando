"""Public Streamlit app for BSAD 6153 (Milestone 5: Database-Grounded Chatbot).

Rules preserved:
- Connects ONLY as the read-only role (APP_DATABASE_URL), never as the owner.
- Chatbot sits behind sign-in (APP_PASSWORD) and enforces session & character limits.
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
import streamlit as st
from dotenv import load_dotenv

from app.chatbot import MAX_MESSAGES_PER_SESSION, MAX_QUESTION_CHARS, run_chatbot

load_dotenv()

FRESHNESS_HOURS = float(os.environ.get("FRESHNESS_HOURS", "24"))

st.set_page_config(
    page_title="Sleeper NFL Analytics & Grounded Assistant",
    page_icon=":bar_chart:",
)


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
    )