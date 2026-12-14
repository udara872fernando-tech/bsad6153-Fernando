# Project Scope: $0 ESPN NFL Fantasy Lineup & Waiver-Wire Assistant (v2.0)

> **Status:** Living Blueprint (Subject to iteration on branch `espn-fantasy`)  
> **Architecture:** `ingest/fetch.py` (`espn-api` + `nflreadpy`) -> PostgreSQL (`db/schema.sql`) -> `strategy/` -> `agent.py` -> `app/streamlit_app.py`

## Core Functional & Technical Requirements

1. **ESPN Fantasy Data Ingestion (`ingest/fetch.py`):** Pull live league rosters, weekly matchups, scoring settings, and free-agent pools via `espn-api`.
2. **Agent Roster Access (`agent.py`):** Expose a read-only SQL tool allowing the LLM agent to inspect the user's active starting lineup, bench, and IR slots on demand.
3. **Full-League Player & Stat Querying (`query_player_history`):** Ground all natural-language player questions in parameterized PostgreSQL queries covering current-season metrics, injury statuses, and player profiles across the entire league.
4. **Multi-Season Historical Backfill (`ingest/load.py`):** Backfill and store all available prior ESPN league seasons and supplemental NFL player logs (via `nflreadpy`) into PostgreSQL using idempotent upserts.
5. **Post-Season Draft & VORP Analytics (`strategy/draft.py`):** Analyze historical league standings, draft outcomes, and Value Over Replacement Player (VORP) to generate data-backed draft boards for future seasons.
6. **Deterministic Lineup Optimization (`optimize_weekly_lineup`):** Compute the highest-scoring legal starting lineup from the user's current roster based on league slot constraints (`QB`, `RB`, `WR`, `TE`, `FLEX`, `D/ST`, `K`) and projected points.
7. **Automated Injury & Bye-Week Roster Substitution:** Automatically flag starters designated as `OUT`, `IR`, `DOUBTFUL`, `QUESTIONABLE`, or `BYE`, and swap in the optimal eligible bench player.
8. **Waiver-Wire Replacement Engine (`scan_waiver_replacements`):** When the user's roster lacks a healthy replacement at a required slot, rank available ESPN free agents by projected value and recommend specific add/drop waiver claims.
9. **Multi-Factor Weekly Projection Model (`strategy/predictor.py`):** Score weekly player performance using a modular predictive pipeline built on free Python data-science libraries (`scikit-learn` / `lightgbm` / `scipy`).
10. **Feature-Rich Performance Engineering:** Incorporate multi-dimensional features—including rolling 3- and 5-week fantasy averages, target/carry shares, red-zone usage, EPA/play, opponent positional defense rankings, Vegas implied totals, and injury reports—to forecast player output.
11. **Zero-Cost Infrastructure Constraint:** Operate strictly on $0 free-tier services (`espn-api`, `nflreadpy`, Neon/local PostgreSQL, free-tier Gemini/Groq/Ollama LLM APIs, and local/free-tier Streamlit hosting).
12. **Educational & Personal Sandbox Scope:** Maintain the codebase as a modular, well-documented learning sandbox designed for personal fantasy football strategy and hands-on Python/AI engineering.
