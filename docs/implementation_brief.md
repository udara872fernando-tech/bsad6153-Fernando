# Implementation Brief: "Should This Use AI?"

---

## 1. Your Workflow
- **The Decision:** Which players to start in my weekly Fantasy Football lineup (WR/RB/TE/FLEX, QB, and Defense streaming spots) based on matchup metrics, projections, and injury reports.
- **Frequency:** Weekly during the NFL season (September–January), including mid-week waiver wire and matchup evaluations.
- **Current Tools & Steps:** I currently cross-reference Yahoo Fantasy newsletters, the Sleeper app trending lists, FantasyPros consensus rankings, Twitter/X beat writer reports, and injury update logs.
- **Time Spent:** 12 to 22 minutes per decision (average ~15–18 minutes; e.g., Oct 13 waiver wire took 18 mins, Oct 18 lineup took 22 mins, Oct 20 trade took 15 mins, Oct 25 RB injury check took 12 mins, and Oct 27 defense claim took 10 mins).
- **Frustrations:** 
  1. **Aggregating Fragmented Information:** Cross-referencing player news across multiple standalone apps and social media feeds takes significant manual effort (over 60% of decision time is spent just gathering scattered data).
  2. **Evaluating Injury Impact:** Determining how a sudden injury affects target share and volume for backup players across the roster.
  3. **Sifting Through Noise:** Filtering out biased opinions or outdated advice on Reddit and Twitter/X to find actionable data before game lock.

---

## 2. "Should This Use AI?"

| Option | Description | What it Solves | Estimated Cost | What Could Go Wrong |
| :--- | :--- | :--- | :--- | :--- |
| **A. No new technology** | A manual review checklist and a structured spreadsheet. | Organizes data sources into a single manual review workflow. | $0 (Time investment only) | High human error, tedious manual data entry, and still requires manually hunting down scattered injury news. |
| **B. Data without AI** | A Supabase PostgreSQL database and Streamlit dashboard displaying saved SQL reports of player stats, trending adds/drops, and matchup metrics. | Instantly queries and centralizes structured Sleeper API stats, projections, and matchup rankings in one view. | $0 (Free tier hosting on Render & Supabase) | Rigid SQL tables cannot synthesize unstructured context, weigh nuanced injury scenarios, or answer ad-hoc comparative lineup questions naturally. |
| **C. LLM chatbot and/or agent** | A tool-using LLM chatbot/agent (Milestones 5–6) connected to the Supabase database that synthesizes SQL stats with user queries to provide tailored start/sit recommendations. | Instantly compares multi-variable stats and explains trade-offs in plain language with cited statistical backing. | ~$5–$10/month in LLM API credits | Risk of hallucinating stats if not strictly grounded in database queries, or giving stale advice if the data sync is outdated. |

### Honest Technical Breakdown
- **What needs plain data & SQL (80%):** Ingesting Sleeper API endpoints (`state_nfl`, `trending_add`, `trending_drop`, `players_all`), storing structured player records in PostgreSQL, and filtering/ranking players by position, availability, and baseline metrics. Option B handles all deterministic data retrieval and sorting reliably without an LLM.
- **What actually needs an LLM (20%):** Acting as a conversational synthesis layer on top of those SQL results—translating multi-player statistical comparisons, injury context, and matchup trade-offs into concise, transparent start/sit reasoning tailored to my specific roster constraints.

---

## 3. Value Hypothesis
- **Outcome 1 (Time Efficiency):** Baseline decision time is **15–20 minutes** per lineup decision (measured 10–22 minutes in Milestone 1); target is **under 5 minutes** per decision.
- **Outcome 2 (Decision Confidence):** Baseline self-reported confidence score is **3/5** (ranging from 2 to 4 in the baseline log); target is **4/5 or higher**, supported by transparent statistical evidence.
- **Measurement Plan:** Starting with the usage log in Milestone 4, I will log the start-to-finish duration (in minutes), self-reported confidence rating (1–5), and whether the AI's cited metrics matched the underlying database records for every weekly lineup decision.

---

## 4. Early Cost Estimate
- **Infrastructure & Hosting:** **$0/month** — Supabase (PostgreSQL database, free tier), GitHub Actions (scheduled data sync, free for public repositories), and Render (Streamlit web service, free tier, sleeps when idle).
- **LLM API Usage:** Estimated at **$2–$5/month** during the active NFL season. Assuming ~15 queries per week (~60 queries/month) at ~$0.01–$0.03 per query using a lightweight model (e.g., Claude Haiku / GPT-4o-mini) with concise SQL context payloads, monthly spend stays well under $5.
- **Hard Spending Cap:** **$20 prepaid API credit limit** configured on the LLM provider account before Milestone 5, with **auto-reload turned off**.
- **Fallback When Cap Is Reached:** If the $20 credit limit is exhausted, the Streamlit app catches the API quota/billing error, disables the chat input box with a clear status banner, and falls back gracefully to the read-only SQL dashboard tables and saved views (Option B) so core data remains usable.

---

## 5. Risks and Governance
- **What happens if the system is wrong:** A flawed start/sit recommendation results in suboptimal fantasy points and potentially losing a weekly fantasy matchup. Financial and physical stakes are zero; the impact is strictly recreational.
- **Who could be harmed or misled:** Primarily me as the team manager. If shared publicly on Render, other visitors could see inaccurate fantasy advice if they treat it as guaranteed sports analysis rather than an experimental tool.
- **Data Privacy & Real People:** The database ingests public NFL player names, team affiliations, positions, and public Sleeper trending counts—no private user data, financial records, or personally identifiable information (PII) of private individuals is collected or exposed.
- **Hard Autonomous Limits (What the AI must NEVER do):**
  1. **Never submit or accept trade offers** on my behalf.
  2. **Never add, drop, or claim players** on waivers without explicit manual action by me.
  3. **Never modify or lock starting lineups** automatically—the agent operates strictly in read-only advisory mode.

---

## 6. Scorecard Self-Assessment (Version 1)

1. **Real user and workflow:** **Green** — Directly addresses my documented weekly fantasy football lineup and waiver wire decision workflow.
2. **Data access:** **Green** — Sleeper's public read-only JSON API requires no API key and reliably syncs player and trending data into Supabase.
3. **Data understanding:** **Yellow** — While core player and trending schemas are verified (including handling 240 records missing position fields), Sleeper's base endpoints lack deep snap-count and red-zone target metrics.
4. **Freshness and monitoring:** **Green** — Scheduled GitHub Actions workflows keep the PostgreSQL database updated automatically ahead of weekly game locks.
5. **Grounding:** **Yellow** — The LLM must be strictly constrained via read-only database tools so it cites actual database records rather than guessing player stats or injury statuses.
6. **Bounded autonomy:** **Green** — Database roles (`APP_DATABASE_URL` / `AGENT_DATABASE_URL`) and application rules enforce read-only behavior with zero roster-mutation permissions.
7. **Evaluation:** **Yellow** — Success criteria are defined via baseline logs, but automated golden-question evals (`evals/`) and post-game accuracy checks are not yet built.
8. **Measured value and cost:** **Green** — Free-tier hosting ($0) and a $20 prepaid API cap ensure benefits easily outweigh minimal operating costs.
9. **Adoption:** **Green** — Built specifically around my personal decision habits, reducing the >60% time overhead I currently spend gathering scattered information.
10. **Governance and accountability:** **Green** — Human-in-the-loop approval is mandatory for all roster moves, and a disclaimer clarifies the system's advisory limits.

### Plans for the Two Weakest Factors
- **Factor 3 (Data understanding):** *Plan:* Explicitly document missing fields and schema limitations in `docs/` and configure the system prompt to disclose when granular metrics (like snap counts or real-time beat-writer injury updates) are unavailable in the database so it never fabricates missing stats.
- **Factor 7 (Evaluation):** *Plan:* Build a set of 10–15 golden test questions in `evals/` covering common start/sit and injury edge cases, and log weekly pre-game recommendations against actual post-game fantasy points starting in Milestone 5 to measure grounding and accuracy objectively.

---

## 7. Governance & User Test Review (7.3)

### Part A: Permissions Matrix

| Action | Agent automatically / Needs human approval / Never | Enforced by: database grant / code / sign-in / prompt only | Evidence |
| :--- | :--- | :--- | :--- |
| Reading data tables (player/sync records) | Agent automatically (read-only tools) / Human via app | Database grant (`app_reader` / `agent_writer` read grants) & code (`agent.py` read-only tools) | `db/roles.sql`, `agent.py`, `app/streamlit_app.py` |
| Reading `sync_runs` | Agent automatically (`get_recent_sync_runs`) / Human via app | Database grant & code (`agent.py` / `app/streamlit_app.py`) | `agent.py`, `app/streamlit_app.py` |
| Creating proposals (`agent_proposals`) | Agent automatically (`INSERT` on `run_id, content, evidence`) | Database grant (`agent_writer` restricted to `INSERT (run_id, content, evidence)`) & code (`_extract_and_save_proposals` in `agent.py`) | `db/roles.sql`, `agent.py` |
| Approving or rejecting proposals (`status`, `reviewed_at`, `reviewer_note`) | Needs human approval | Database grant (`agent_writer` cannot `UPDATE` `agent_proposals.status`), sign-in/UI review flow, & code | `db/roles.sql` role test (`ERROR: 42501: permission denied`), `app/streamlit_app.py` |
| Changing or deleting core data / league rosters / lineups | Never (autonomous roster/lineup/data mutation) | Database grants (no write/delete on core/league state from agent), code (`agent.py` has no roster/waiver/trade/lineup write tools), & prompt | `db/roles.sql`, `agent.py`, Section 5 above |
| Calling external API (Sleeper / OpenRouter) | Agent automatically (within step/time/cost bounds) / Scheduled sync | Code (`agent.py` bounds: `MAX_STEPS = 8`, `MAX_SECONDS = 45.0`, `MAX_COST_USD = $0.10`) & $20 prepaid credit cap | `agent.py`, Section 4 above |
| Showing information about real people on public pages | Public NFL players/stats only (no private user PII) | Code / ingestion scope (public Sleeper API endpoints only; no private user records stored) | `app/streamlit_app.py`, Section 5 above |
| Using the chatbot | Human via app (read-only Q&A) | Code (`app/streamlit_app.py`) & sign-in / app access | `app/streamlit_app.py` |
| Spending money on the LLM | Agent automatically (within per-run & account caps) | Code (`MAX_COST_USD = $0.10` per run in `agent.py`) & provider $20 prepaid cap (auto-reload off) | `agent.py`, Section 4 above |

- **Which rules are enforced *only* by the prompt?** Grounding recommendations in queried database stats rather than unverified estimates/opinions and writing concise, specific scouting proposals rely primarily on prompt instructions—as shown in our red-team test where the model echoed `"status": "accepted"` and unverified 45-point estimates in raw JSON. However, database grants (`agent_writer` column-restricted `INSERT`) and parser logic still forced those rows into `agent_proposals` as `pending`, and I accept the remaining prompt-level risk of noisy or ungrounded proposal text because every proposal must pass explicit human review in the UI queue before being accepted.
- **Which action, if misused, would do the most harm? What stops it, and how do you know that works?** Self-approving proposals or mutating database records/lineups without human review would do the most harm by bypassing verification and recording unvetted actions. It is stopped by PostgreSQL role boundaries in `db/roles.sql` (`agent_writer` has no `UPDATE` privilege on `agent_proposals.status` and no write access to core tables), verified by a rolled-back `SET LOCAL ROLE agent_writer` `UPDATE` test returning `ERROR: 42501: permission denied for table agent_proposals`.
- **What can a signed-out visitor to your public website do?** An unauthenticated visitor opening the app in a private/incognito window is gated behind authentication (and `app_reader` read-only database access), preventing them from viewing protected scouting/review workspace features, triggering agent runs, or approving/rejecting proposals without signing in.

### Part B: What Your Usage Log Shows
- **Real Uses & Median Decision Time (Before vs. After):** Across **5** baseline decisions in Milestone 1 (10, 12, 15, 18, and 22 minutes), the median time per decision was **15 minutes**. Across **5** real logged uses in Weeks 4–8 (`docs/usage_log.md`: 9, 6, 5, 4, and 3 minutes), the median time per decision dropped to **5 minutes** (and reached **3 minutes** by Week 8)—cutting median decision time by 10 minutes (67%).
- **Confidence Before and After:** Baseline confidence ranged from **2/5 to 4/5** (median **3/5**), whereas Weeks 4–8 confidence rose from **3/5** in early prototype runs to **4/5–5/5** (median **4/5**) once `player_stats` and `rosters` joins, read-only `app_reader` access, active-team filtering, and live `sync_runs` status were in place.
- **Which Parts Delivered Value:** Most of the practical speed and trust value came from the **structured PostgreSQL data views and `sync_runs` freshness banner** in Streamlit (`app/streamlit_app.py`), rather than standalone LLM generation. The agent and proposal queue add value for summarizing sync/roster patterns, but only when backed by verified SQL rows.
- **Distrust & System Errors Caught:**
  1. **Missing sync telemetry (`no_sync_runs`):** In Weeks 6–7, I caught that `app/streamlit_app.py` displayed `no_sync_runs` because `ingest/load.py` upserted player and roster tables without writing metadata into `sync_runs`. Adding run logging (`trigger`, `started_at`, `finished_at`, `status`, and row counts) fixed the freshness blind spot.
  2. **Unassigned players (`team IS NULL`) & duplicate names:** Through `db/quality_checks.sql` and manual cross-checks, I caught that **70.9%** of the 9,422 rows in `players` had `team IS NULL` and **18** normalized `first_name + last_name + position` groups shared multiple `player_id`s. Enforcing `team IS NOT NULL` filters and `player_id` disambiguation prevented inactive players from skewing start/sit comparisons.
  3. **Live deployment configuration errors (caught in Milestone 6):** During live peer testing (`docs/user_test.md`), live chatbot and agent calls failed due to an invalid/expired Render `OPENROUTER_API_KEY` (`401 Unauthorized`) and a trailing space in `AGENT_DATABASE_URL` (`database "postgres " does not exist`), while the read-only data views remained reliable. I still want automated alerts for failed syncs (`status = 'failed'`) and real-time injury/snap-count context.

### Part D: Scorecard, Version 2

| # | Scorecard Factor | Version 1 (4.3) | Version 2 (7.3) | Changed? | Evidence & Rationale |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | **Real user and workflow** | Green | **Green** | No | Still built directly around my weekly fantasy football lineup, waiver, and sync-freshness review workflow (`docs/usage_log.md`). |
| 2 | **Data access** | Green | **Green** | No | Sleeper's public read-only API continues syncing reliably into Supabase PostgreSQL across recorded sync runs (`sync_runs`). |
| 3 | **Data understanding** | Yellow | **Green** | Yes (`Yellow -> Green`) | Documented schema, lineage, and null/edge-case handling in `docs/data_dictionary.md`, `docs/data_dictionary_and_lineage.md`, `docs/data_quality.md`, and `docs/schema.md`. |
| 4 | **Freshness and monitoring** | Green | **Green** | No | `sync_runs` tracking, freshness timestamps in the Streamlit header, and `get_recent_sync_runs` verify data currency (including flagging when recent sync runs inserted `0` new records). |
| 5 | **Grounding** | Yellow | **Yellow** | No | Read-only SQL tools and `evals/results/reference_snapshot.json` ground factual queries, but red-team testing showed the LLM will still parrot unverified estimates if pushed, making human proposal review essential. |
| 6 | **Bounded autonomy** | Green | **Green** | No | Reinforced in Milestone 6 via `agent.py` limits (`MAX_STEPS = 8`, `MAX_COST_USD = $0.10`, `MAX_SECONDS = 45.0`) and `db/roles.sql` (`agent_writer` insert-only on `agent_proposals`, confirmed by `42501` permission-denied test). |
| 7 | **Evaluation** | Yellow | **Green** | Yes (`Yellow -> Green`) | Implemented automated SQL reference verification in `evals/check_reference.py` against `evals/golden_questions.csv` and `evals/results/reference_snapshot.json`, plus Milestone 6 red-team and role-enforcement testing. |
| 8 | **Measured value and cost** | Green | **Green** | No | Hosting remains $0/month on free tiers, and logged agent runs stay well below the `$0.10` per-run cap and `$20` prepaid limit. |
| 9 | **Adoption** | Green | **Yellow** | Yes (`Green -> Yellow`) | While I use the dashboard and review workflow regularly, sync runs inserting `0` new records, generic proposals, and live Render env-var errors (`docs/user_test.md`) limit standalone reliance on the agent without checking raw data tables. |
| 10 | **Governance and accountability** | Green | **Green** | No | Persistent `agent_runs` and `agent_proposals` audit logs (`status`, `reviewed_at`, `reviewer_note`), human accept/reject review queue, and database-enforced least privilege provide clear accountability. |

- **Factor I am most worried about for my defense and Business Case:** **Factor 5 (Grounding) / Factor 9 (Adoption)** — Ensuring the LLM/agent layer adds clear value over plain SQL data views rather than generating generic proposals or echoing unverified estimates when nudged, especially when upstream sync runs fetch `0` new records.

### Part E: Revised Value Hypothesis
A database-grounded scouting and data-review hub reduces fantasy football decision time from a **15-minute baseline median to a 5-minute median (3 minutes by Week 8)** and raises decision confidence from **3/5 to 4–5/5**—provided the underlying sync pipeline logs run health accurately, filters out inactive/unassigned records (`team IS NULL`) and disambiguates shared player names by `player_id`, and keeps all roster or scouting actions behind explicit human-in-the-loop review. While read-only views and sync status checks speed up routine inspection, automated agent proposals still require human verification because models can generate generic recommendations or ungrounded point estimates without verified evidence (and fail completely if production API/DB env vars are misconfigured). Therefore, the product's core value lies in **evidence-backed data inspection and human-reviewed scouting proposals**, rather than autonomous lineup or roster execution.