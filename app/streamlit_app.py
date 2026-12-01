"""Public website for my BSAD 6153 project: fantasy football decision views.

Run it locally from the project folder:

    streamlit run app/streamlit_app.py

The spec for this page is docs/app_spec.md. Rules this file follows, and must keep following:
  * It connects ONLY as the read-only role (APP_DATABASE_URL), never as the owner.
  * Every query is a fixed SELECT; user choices go in as %s parameters, never pasted into SQL.
  * Visitors never see tracebacks, connection details, owner_id, raw payloads, or
    sync_runs.error_message.
  * Anything that spends money (the chatbot) or acts (the agent) sits behind the sign-in.
"""

import hmac
import logging
import os
from datetime import datetime, timezone

import pandas as pd
import psycopg
import streamlit as st
from dotenv import load_dotenv

# Locally, secrets come from .env. On Render they come from the service's environment settings.
load_dotenv()

# Week 3 freshness guarantee: data older than this triggers a visible warning.
FRESHNESS_HOURS = float(os.environ.get("FRESHNESS_HOURS", "24"))
SYNC_INTERVAL_HOURS = 6  # .github/workflows/sync.yml runs every 6 hours
CACHE_TTL_SECONDS = 600  # 10 minutes, well under the 6-hour sync interval

log = logging.getLogger("bsad6153.app")

st.set_page_config(page_title="Fantasy Football Decision Board", page_icon=":football:", layout="wide")


# ---------------------------------------------------------------------------
# Database access
# ---------------------------------------------------------------------------

class DataUnavailable(Exception):
    """Raised with a short, visitor-safe reason. Never carries database error text."""


# Position as shown to visitors: NULL, empty, and whitespace-only all become UNKNOWN.
POSITION_EXPR = "COALESCE(NULLIF(BTRIM(p.position, E' \\t\\r\\n'), ''), 'UNKNOWN')"


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def _cached_query(sql: str, params: tuple) -> pd.DataFrame:
    # Streamlit caches only successful results, so a brief outage doesn't stick for the TTL.
    # Tuples inside params (used for "= ANY(%s)") are turned into lists, which psycopg sends as arrays.
    bound = tuple(list(p) if isinstance(p, tuple) else p for p in params)
    with psycopg.connect(os.environ["APP_DATABASE_URL"], connect_timeout=10) as conn:
        conn.read_only = True  # second guard on top of the app_reader role
        cur = conn.execute(sql, bound)
        cols = [d.name for d in cur.description]
        rows = cur.fetchall()
    return pd.DataFrame(rows, columns=cols)


def run_query(sql: str, params: tuple = ()) -> pd.DataFrame:
    """Run a fixed SELECT with bound parameters. Raises DataUnavailable with a safe reason."""
    if not os.environ.get("APP_DATABASE_URL"):
        raise DataUnavailable("not_configured")
    try:
        return _cached_query(sql, params)
    except psycopg.errors.UndefinedTable:
        log.warning("Query failed: a table is missing")
        raise DataUnavailable("missing_table") from None
    except psycopg.Error as exc:
        # Log only the error class: messages can include host names or SQL details.
        log.warning("Query failed: %s", type(exc).__name__)
        raise DataUnavailable("db_error") from None


FRIENDLY = {
    "not_configured": "The database isn't connected yet. Add APP_DATABASE_URL to the environment.",
    "missing_table": "This data isn't set up yet. Please check back later.",
    "db_error": "The data is unavailable right now. Please try again in a minute.",
}


def show_unavailable(reason: str) -> None:
    st.warning(FRIENDLY.get(reason, FRIENDLY["db_error"]))


def to_float(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """NUMERIC comes back as Decimal; charts and formatting want floats."""
    for c in cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    return df


# ---------------------------------------------------------------------------
# Freshness banner (reads sync_runs status and time only, never error_message)
# ---------------------------------------------------------------------------

SQL_LAST_SUCCESS = "SELECT MAX(finished_at) AS finished_at FROM sync_runs WHERE status = %s"
SQL_LAST_RUN = """
    SELECT status, COALESCE(finished_at, started_at) AS at
    FROM sync_runs
    ORDER BY started_at DESC
    LIMIT %s
"""


def freshness_banner() -> str | None:
    """Show the banner and return a short 'as of' string for captions (or None)."""
    try:
        last_ok = run_query(SQL_LAST_SUCCESS, ("success",))
        last_run = run_query(SQL_LAST_RUN, (1,))
    except DataUnavailable as e:
        if str(e) == "missing_table":
            st.info("No sync history yet, so data freshness can't be shown.")
        else:
            show_unavailable(str(e))
        return None

    finished_at = last_ok["finished_at"].iloc[0] if not last_ok.empty else None
    if finished_at is None or pd.isna(finished_at):
        st.warning("The data has never been synced successfully, so these numbers may be incomplete.")
        return None

    finished_at = pd.Timestamp(finished_at).to_pydatetime()
    if finished_at.tzinfo is None:
        finished_at = finished_at.replace(tzinfo=timezone.utc)
    hours_old = (datetime.now(timezone.utc) - finished_at).total_seconds() / 3600
    as_of = f"{finished_at.astimezone(timezone.utc):%Y-%m-%d %H:%M} UTC"
    message = f"Data last synced {as_of} ({hours_old:.1f} hours ago)."

    if hours_old > FRESHNESS_HOURS:
        st.warning(
            f"This data may be out of date: it is older than our {FRESHNESS_HOURS:g}-hour "
            f"freshness guarantee. {message}"
        )
    else:
        st.success(message)

    if not last_run.empty and last_run["status"].iloc[0] in ("failed", "partial"):
        at = pd.Timestamp(last_run["at"].iloc[0])
        st.warning(
            f"The most recent sync attempt ({at:%Y-%m-%d %H:%M} UTC) finished with status "
            f"'{last_run['status'].iloc[0]}'. Showing data from the last successful sync."
        )
    return as_of


# ---------------------------------------------------------------------------
# Queries for the views (fixed SQL, parameters only)
# ---------------------------------------------------------------------------

SQL_SEASONS = "SELECT DISTINCT season FROM player_stats WHERE season IS NOT NULL ORDER BY season DESC"

SQL_WEEK_BOUNDS = """
    SELECT MIN(week) AS min_week, MAX(week) AS max_week
    FROM player_stats
    WHERE season = %s
"""

SQL_POSITIONS = f"""
    SELECT DISTINCT {POSITION_EXPR} AS position
    FROM players p
    JOIN player_stats s ON s.player_id = p.player_id
    WHERE s.season = %s
    ORDER BY 1
"""

# A. Top rosters. Reads only the rosters table: player_stats has no roster_id column (ingest/load.py
# loads stats by player_id, week and season only), so points can't be attributed to rosters here.
# One row per roster (roster_id is the primary key), so nothing can be duplicated.
# owner_id and raw are intentionally not selected.
SQL_TOP_ROSTERS = """
    SELECT r.roster_id,
           r.wins,
           r.losses,
           r.wins + r.losses AS games_played
    FROM rosters r
    ORDER BY r.wins DESC, r.losses ASC, r.roster_id ASC
    LIMIT %s
"""

# B. Week-to-week scoring. One table only, so there is no join to duplicate rows.
SQL_WEEKLY = """
    SELECT s.week,
           COUNT(*) AS stat_rows,
           ROUND(AVG(s.points)::numeric, 2) AS avg_points,
           ROUND(SUM(s.points)::numeric, 2) AS total_points,
           ROUND(MAX(s.points)::numeric, 2) AS highest_points
    FROM player_stats s
    WHERE s.season = %s AND s.week BETWEEN %s AND %s
    GROUP BY s.week
    ORDER BY s.week
"""

# C. Average points by position. players.player_id is the primary key, so joining it to
# player_stats is many-to-one and keeps exactly one row per stat line (no duplicates).
SQL_BY_POSITION = f"""
    SELECT {POSITION_EXPR} AS position,
           COUNT(DISTINCT p.player_id) AS player_count,
           COUNT(*) AS stat_rows,
           ROUND(AVG(s.points)::numeric, 2) AS avg_points_per_game
    FROM player_stats s
    JOIN players p ON p.player_id = s.player_id
    WHERE s.season = %s
      AND s.week BETWEEN %s AND %s
      AND {POSITION_EXPR} = ANY(%s)
    GROUP BY 1
    ORDER BY avg_points_per_game DESC
"""


# ---------------------------------------------------------------------------
# Sign-in (kept from the starter for the Week 5-6 assistant)
# ---------------------------------------------------------------------------

def signed_in():
    """Simple password sign-in for the parts of the site that spend money or take actions.

    The password lives in the APP_PASSWORD environment variable, never in code. Share it
    with the instructors privately. An alternative is Streamlit's built-in st.login(),
    which signs people in with an identity provider such as Google; it needs extra setup.
    """
    if st.session_state.get("signed_in"):
        return True
    expected = os.environ.get("APP_PASSWORD", "")
    if not expected:
        st.info("Sign-in isn't set up yet. Add APP_PASSWORD to your environment (Week 5).")
        return False
    with st.form("sign_in"):
        attempt = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in"):
            # compare_digest avoids leaking information through timing differences.
            if hmac.compare_digest(attempt.encode(), expected.encode()):
                st.session_state["signed_in"] = True
                st.rerun()
            else:
                st.error("That password is incorrect.")
    return False


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

st.title("Fantasy Football Decision Board")
st.caption(
    "Historical fantasy points from one Sleeper league, to support weekly start/sit and roster "
    "decisions. Advisory only: no lineup, waiver, or trade moves are made here."
)

as_of = freshness_banner()
as_of_note = f"As of the sync on {as_of}." if as_of else "Sync time unknown."


def render_views() -> None:
    # Sidebar filters. Every value chosen here is sent to SQL as a bound parameter.
    st.sidebar.header("Filters")
    try:
        seasons = run_query(SQL_SEASONS)
    except DataUnavailable as e:
        show_unavailable(str(e))
        return
    if seasons.empty:
        st.info("No player stats have been loaded yet, so there is nothing to show.")
        return

    season = st.sidebar.selectbox("Season", seasons["season"].astype(str).tolist())

    try:
        bounds = run_query(SQL_WEEK_BOUNDS, (season,))
        positions = run_query(SQL_POSITIONS, (season,))
    except DataUnavailable as e:
        show_unavailable(str(e))
        return
    if bounds.empty or pd.isna(bounds["min_week"].iloc[0]):
        st.info(f"No weeks are recorded for season {season}.")
        return

    lo, hi = int(bounds["min_week"].iloc[0]), int(bounds["max_week"].iloc[0])
    if lo == hi:
        week_from = week_to = lo
        st.sidebar.write(f"Week {lo} is the only week recorded for this season.")
    else:
        week_from, week_to = st.sidebar.slider("Weeks", min_value=lo, max_value=hi, value=(lo, hi))

    pos_options = positions["position"].tolist() if not positions.empty else []
    chosen_positions = st.sidebar.multiselect(
        "Positions (view C)", pos_options, default=pos_options,
        help="Players with a missing or blank position are grouped as UNKNOWN.",
    )
    top_n = st.sidebar.number_input("Rosters to show (view A)", min_value=1, max_value=50, value=10)

    week_label = f"week {week_from}" if week_from == week_to else f"weeks {week_from}–{week_to}"

    tab_a, tab_b, tab_c = st.tabs(
        ["A. Top Rosters", "B. Week-to-Week Scoring", "C. Average Points by Position"]
    )

    with tab_a:
        st.subheader("Which rosters are performing best?")
        try:
            df = run_query(SQL_TOP_ROSTERS, (int(top_n),))
        except DataUnavailable as e:
            show_unavailable(str(e))
        else:
            if df.empty:
                st.info("No rosters have been loaded yet.")
            else:
                df["roster"] = "Roster " + df["roster_id"].astype(str)
                st.bar_chart(df, x="roster", y=["wins", "losses"], horizontal=True, stack=False)
                st.dataframe(
                    df[["roster_id", "wins", "losses", "games_played"]],
                    hide_index=True, width="stretch",
                )
                st.caption(
                    "Current season record from the league, ranked by wins, then fewest losses. "
                    "The season and week filters don't apply here: the database stores each roster's "
                    "record, not week-by-week roster points. Rosters are shown by roster number only. "
                    + as_of_note
                )

    with tab_b:
        st.subheader("How has league scoring changed week to week?")
        try:
            df = run_query(SQL_WEEKLY, (season, week_from, week_to))
        except DataUnavailable as e:
            show_unavailable(str(e))
        else:
            if df.empty:
                st.info("No weekly scores match these filters.")
            else:
                df = to_float(df, ["avg_points", "total_points", "highest_points"])
                st.line_chart(df, x="week", y="avg_points")
                st.dataframe(df, hide_index=True, width="stretch")
                st.caption(
                    f"Average, total and highest points per player stat line, season {season}, "
                    f"{week_label}. 'stat_rows' is how many records each week is based on. {as_of_note}"
                )

    with tab_c:
        st.subheader("Which positions score the most per game?")
        if not chosen_positions:
            st.info("Pick at least one position in the sidebar.")
        else:
            try:
                df = run_query(
                    SQL_BY_POSITION, (season, week_from, week_to, tuple(chosen_positions))
                )
            except DataUnavailable as e:
                show_unavailable(str(e))
            else:
                if df.empty:
                    st.info("No scores match these positions and weeks.")
                else:
                    df = to_float(df, ["avg_points_per_game"])
                    st.bar_chart(df, x="position", y="avg_points_per_game", sort="-avg_points_per_game")
                    st.dataframe(df, hide_index=True, width="stretch")
                    st.caption(
                        f"Season {season}, {week_label}. UNKNOWN groups players whose position is "
                        "missing or blank in the source data; they are shown, not dropped. Positions "
                        "with few stat rows can have unusually high or low averages. " + as_of_note
                    )


st.header("Data")
render_views()

st.header("Assistant")
if signed_in():
    st.write("Your Week 5 chatbot goes here, and your Week 6 agent after it.")
    if st.button("Sign out"):
        st.session_state["signed_in"] = False
        st.rerun()

with st.expander("About this site and its scope"):
    st.markdown(
        f"""
**What this is.** A student project for BSAD 6153 AI Implementations at Newman University.
I use it to make weekly fantasy football start/sit and roster decisions. It only gives advice:
every lineup, waiver and trade move is made by hand in Sleeper.

**Where the data comes from.** Historical fantasy points, rosters and player details from **one
Sleeper league**, pulled from Sleeper's public API. Data provided by Sleeper (sleeper.com).
Rosters are shown by roster number; league members' identities are not shown.

**How fresh it is.** A scheduled job syncs the data about every {SYNC_INTERVAL_HOURS} hours. The banner at
the top shows the last successful sync, and turns into a warning if the data is older than
{FRESHNESS_HOURS:g} hours. Pages cache results for {CACHE_TTL_SECONDS // 60} minutes.

**Known gaps.** About 71% of players have no recorded NFL team, and a few have no position
(shown as UNKNOWN). The numbers are past fantasy points, not real-world football stats.

**Questions this site declines, and why:**
- *NFL team rankings*: team is missing for most players, and these are fantasy rosters, not NFL rosters.
- *Predictions of future scores*: the database stores only past results and has no forecasting model.
- *Passing yards or completion percentage*: only fantasy points are stored, not verified stat breakdowns.

On Render's free tier the site sleeps when idle, so the first visit can take about a minute.
"""
    )
