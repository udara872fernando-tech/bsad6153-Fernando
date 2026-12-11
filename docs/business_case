## 1. Executive Summary

Weekly fantasy football lineup and waiver decisions require manually reconciling player metadata, roster status, trending activity, and data freshness across scattered sources before game lock. To address this, we built the Scouting & Data Review Hub—a Streamlit web application (`bsad6153-project`) backed by Supabase PostgreSQL (`app_reader` and `agent_writer` roles), scheduled syncs into `sync_runs`, a read-only chatbot, and a bounded scouting agent (`agent.py`) that saves `pending` proposals to `agent_proposals` for human review. Evidence from five logged uses in Weeks 4–8 shows median decision time dropped from 15 minutes at baseline to 5 minutes (reaching 3 minutes in Week 8) and confidence rose from a 3/5 baseline median to 4–5/5, driven primarily by structured SQL views and `sync_runs` freshness checks rather than autonomous AI. Infrastructure stays at $0/month on free tiers (`0.1 CPU`, `512 MB RAM` on Render with ~50+ second cold-start delays) and logged agent runs averaged $0.000644 ($0.005796 total across 9 runs; 2,914 avg input and 345 avg output tokens) within a $20 prepaid cap, though peer testing on Render hit `401 Unauthorized` and database connection errors from un-sanitized environment variables. We recommend keeping the system in pilot mode—relying on the SQL views and human-reviewed proposals while holding off on broader rollout—until live Render environment variables are verified, credentials are rotated, and post-sync proposal quality is confirmed.

*Evidence Sources: `docs/usage_log.md` (baseline vs. Weeks 4–8 timing/confidence logs), `docs/implementation_brief.md` (architecture & data profile), `evals/results/` (eval pass rates), and Render deployment logs.*

## 2. Problem and Workflow

**Target User & Decision Cadence:** As an active fantasy football manager during the NFL regular season (September–January), I make weekly lineup (QB, RB, WR, TE, FLEX, and streaming Defense), waiver-wire, and trade decisions ahead of Thursday and Sunday game locks.

**Baseline Manual Workflow & Pain Points:** Prior to building this system, each decision required manually cross-referencing five separate sources—Yahoo Fantasy newsletters, Sleeper trending lists, FantasyPros consensus rankings, beat-writer injury logs, and Twitter/X feeds. Across five logged baseline decisions in Milestone 1 (taking 10, 12, 15, 18, and 22 minutes; **median 15 minutes**), over **60% of decision time** was spent just gathering scattered information rather than analyzing trade-offs. Three recurring bottlenecks degraded decision speed and confidence (baseline range **2/5 to 4/5**, **median 3/5**):
* **Fragmented Data Aggregation:** Switching across disconnected apps and social feeds to align player availability, recent production, and league trending activity.
* **Unfiltered Noise & Inactive Records:** Sifting through biased commentary and raw roster dumps where **70.9%** of the 9,422 player records lacked an active NFL team (`team IS NULL`) and **18** normalized `first_name + last_name + position` groups shared duplicate `player_id`s.
* **Nuanced Injury & Matchup Synthesis:** Quickly weighing how late-week injury updates shift volume and start/sit trade-offs across flex candidates.
**Why This Workflow Uses a Hybrid SQL + AI Architecture (80/20 Split):** Deterministic ingestion, normalization, active-team filtering (`team IS NOT NULL`), and freshness tracking (`sync_runs`) handle **80%** of the workload via PostgreSQL and Streamlit views without an LLM. The remaining **20%**—synthesizing multi-player statistical comparisons and explaining start/sit trade-offs in plain language—is handled by a read-only, tool-using LLM agent constrained to verified database outputs and human-in-the-loop proposal review.
*Evidence Sources: `docs/usage_log.md` (5 baseline decisions, Oct 2026) and `docs/implementation_brief.md` (Sections 1–2: Target User, Workflow, and 80/20 SQL/AI split).*

## 3. "Should This Use AI?" Revisited

Revisiting the three architectural options framed in the Implementation Brief (**Option A:** No new technology / manual checklist; **Option B:** Data without AI via PostgreSQL and Streamlit; **Option C:** Tool-using LLM chatbot and agent), empirical evidence from Weeks 4–8 (`docs/usage_log.md`) and Milestone 6 peer testing (`docs/user_test.md`) shows that **most of the realized speed and trust value came from plain data and SQL (Option B), while the chatbot and agent (Option C) delivered targeted synthesis value only when anchored to verified database rows**:
| Architectural Option | Role in System | Realized Value & Empirical Evidence | Limitations & Observed Failure Modes |
| :--- | :--- | :--- | :--- |
| **Option A: No New Technology** (Manual spreadsheet & checklists) | Baseline reference only (Milestone 1) | Established baseline benchmarks across 5 decisions (**10–22 min**, **15 min median**; confidence **2/5–4/5**, **3/5 median**). | High manual aggregation overhead (**>60%** of decision time) and manual cross-checking across five disconnected sources. |
| **Option B: Data Without AI** (PostgreSQL + Streamlit SQL views & `sync_runs`) | **Core Value Driver (~80% of workload)** | Drove the primary drop in decision time from a **15-minute** baseline median to **5 minutes** in Weeks 4–8 (reaching **3 minutes** in Week 8) and raised confidence to **4/5–5/5** by centralizing Sleeper API data, filtering out the **70.9%** inactive `team IS NULL` records, disambiguating **18** duplicate name groups by `player_id`, and displaying live `sync_runs` freshness (`18,855` fetched / `9,423` updated). In peer testing (`docs/user_test.md`), Task 1 completed cleanly in **3 minutes** with zero errors. | Rigid SQL views cannot translate multi-variable player trade-offs into natural-language reasoning or summarize broader sync/roster anomalies on demand. |
| **Option C1: Read-Only LLM Chatbot** (Grounded Q&A in `app/streamlit_app.py`) | **Conversational Synthesis (~10% of workload)** | Answers ad-hoc start/sit and freshness questions in plain English using read-only SQL context, verified by automated SQL reference checks (`evals/check_reference.py`) against `evals/golden_questions.csv`. | Depends on external API availability and valid credentials; blocked during live peer testing by an expired Render `OPENROUTER_API_KEY` (`401 Unauthorized`). |
| **Option C2: Bounded Tool-Using Agent** (`agent.py` + `agent_proposals` queue) | **Asynchronous Scouting & Audit (~10% of workload)** | Runs multi-step read-only database checks (bounded at `MAX_STEPS = 8`, `MAX_SECONDS = 45.0`, `MAX_COST_USD = $0.10`) to draft structured scouting proposals into `agent_proposals` (`pending`) for human accept/reject review. | Generated generic proposals when upstream syncs inserted `0` new records, echoed unverified estimates under red-team prompting, and failed in peer testing due to a trailing space in `AGENT_DATABASE_URL`. |
**Verdict on Architecture Allocation:** Option B (normalized SQL views, active-team filtering, and `sync_runs` telemetry) is indispensable and provides the majority of the speed and reliability gains at **$0/month**. Adding Option C (chatbot + bounded agent) is justified strictly as a thin, read-only synthesis and proposal-drafting layer on top of that SQL foundation—never as a standalone data source or an autonomous decision-maker.
*Evidence Sources: `docs/implementation_brief.md` (Section 2: "Should This Use AI?" & Section 7 Parts B/D/E), `docs/usage_log.md` (Weeks 4–8 decision logs), `docs/user_test.md` (Tasks 1–3), and `evals/check_reference.py`.*
## 4. Measured Results

### Milestone 5 vs. Milestone 6 Evaluation Comparison

Between Milestone 5 (read-only chatbot Q&A) and Milestone 6 (bounded tool-using agent + governance hardening), evaluation coverage expanded from SQL reference verification to end-to-end role isolation, red-team boundary testing, and live peer usability testing:

| Evaluation Dimension | Milestone 5 (Read-Only Chatbot) | Milestone 6 (Bounded Agent & Governance) | Key Finding & Trajectory |
| :--- | :--- | :--- | :--- |
| **SQL Reference & Grounding** | Verified **12** benchmark queries (`Q01`–`Q12`) in `evals/check_reference.py` against `evals/golden_questions.csv` and `evals/results/reference_snapshot.json` (100% deterministic SQL match). | Preserved `Q01`–`Q12` SQL snapshot grounding and added read-only tool inspection (`get_recent_sync_runs`, player/roster lookup tools) for agent runs. | Grounded SQL lookups remain 100% reproducible, though red-team nudging showed the LLM can still parrot unverified estimates in free text if not reviewed. |
| **Autonomy & DB Role Enforcement** | Enforced read-only `APP_DATABASE_URL` (`app_reader`) with zero write access to core player or roster tables. | Added `agent_writer` role (`db/roles.sql`) restricted to `INSERT (run_id, content, evidence)` on `agent_proposals`; verified via rolled-back `SET LOCAL ROLE agent_writer` `UPDATE` test returning `ERROR: 42501: permission denied`. | Database-level least privilege guarantees the agent cannot self-approve proposals or alter league/roster state even under adversarial prompts. |
| **Execution & Spend Bounds** | Single-turn chat Q&A constrained by `$20` prepaid API credit limit (auto-reload disabled) and SQL fallback banner. | Enforced hard runtime caps in `agent.py` (`MAX_STEPS = 8`, `MAX_SECONDS = 45.0`, `MAX_COST_USD = $0.10`), logging **$0.005796** total across 9 runs (**$0.000644** average per run). | Runtime and spend guardrails prevent runaway loops while keeping per-run inference costs well under a tenth of a cent. |
| **Live Production Readiness** | Local and prototype SQL views verified cleanly. | Live Render peer test (`docs/user_test.md`) surfaced an expired `OPENROUTER_API_KEY` (`401 Unauthorized`) on chatbot calls and a trailing space in `AGENT_DATABASE_URL` (`database "postgres " does not exist`) on agent runs. | Automated evals passed locally, but live deployment requires strict environment-variable validation and safe error sanitization before wider rollout. |

### Usage Log vs. Value Hypothesis (Baseline vs. Target)

Comparing the five Milestone 1 baseline decisions against five real tool-assisted decisions in Weeks 4–8 (`docs/usage_log.md`) confirms that the system met both core outcomes of the Value Hypothesis:

| Outcome Metric | Milestone 1 Baseline (5 Decisions) | Implementation Brief Target | Weeks 4–8 Actual (5 Decisions) | Result vs. Target |
| :--- | :--- | :--- | :--- | :--- |
| **Decision Time** | **15 min median** (range: 10–22 min) | **Under 5 min** per decision | **5 min median** (9 → 6 → 5 → 4 → **3 min** in Week 8) | **Met** (67% median reduction; reached 3 min once `sync_runs` & active-team filters were live) |
| **Decision Confidence** | **3/5 median** (range: 2/5–4/5) | **4/5 or higher** | **4/5 median** (3 → 4 → 3 → 4 → **5/5** in Week 8) | **Met** (driven by `player_id` disambiguation, `team IS NOT NULL` filtering, and live sync timestamps) |

### What First-Time Classmate Testing Revealed (`docs/user_test.md`)

During a live screen-share test on December 10, 2026 with classmate **Tyler Douglas Tieman**, three structured tasks exposed a clear divide between the SQL dashboard's reliability and live Render configuration fragility:
- **Data View Task (Passed — 3 min, 0 errors, no coaching):** The tester independently verified the latest sync timestamp and looked up active player records, noting that visible update timestamps immediately built trust in data currency.

- **Chatbot & Agent Tasks (Blocked — 4 min & 3 min, coaching required after >2 min):** The chatbot failed with an OpenRouter `401 Unauthorized` error (preventing verification of its should-decline guardrail on roster mutations), and the agent failed with a PostgreSQL connection error (`database "postgres " does not exist`) caused by a trailing space in Render's `AGENT_DATABASE_URL`, exposing a raw Python traceback in the UI.
- **User Trust Takeaway:** The tester confirmed he would use the hub to consolidate player data and scouting notes once the API key and connection string are fixed, and emphasized that he would **never allow the system to execute trades, waiver claims, or lineup changes without explicit human approval**.

*Evidence Sources: `docs/usage_log.md` (baseline vs. Weeks 4–8 logs), `docs/implementation_brief.md` (Sections 3, 4 & 7 Parts A/B/D), `docs/user_test.md` (12/10/26 live session), and `evals/results/reference_snapshot.json`.*

## 5. Measured Cost

### Unit, Monthly, and 100-User Scaled Costs

Across logged OpenRouter runs (`gpt-4o-mini` pricing configured in `agent.py` at **$0.15 / 1M input tokens** and **$0.60 / 1M output tokens**), actual variable LLM spend remained orders of magnitude below budget—averaging **$0.000644 per agent run** (**$0.005796** total across 9 logged runs; ~2,914 average input tokens and ~345 average output tokens) and roughly **$0.0002–$0.0003 per single-turn chatbot question**:

| Cost Category | Early Estimate (`implementation_brief.md`) | Measured Actual (1 User: ~15 Qs + ~4 Agent Runs/Wk) | Projected at 100 Similar Users (~6,000 Qs + ~1,600 Runs/Mo) |
| :--- | :--- | :--- | :--- |
| **Per Chatbot Question** | ~$0.01–$0.03 / query | **~$0.00025** (~1,200 in / ~120 out tokens) | ~$0.00025 / query |
| **Per Bounded Agent Run** | Not separately estimated | **$0.000644** avg ($0.005796 across 9 runs; capped at `$0.10`) | ~$0.000644 / run |
| **Monthly Variable LLM API Spend** | **$2.00–$5.00 / month** (~60 queries/mo) | **~$0.025 / month** (~60 Qs + 16 agent runs/mo) | **~$2.53 / month** (~$1.50 Qs + ~$1.03 agent runs) |
| **Cloud Hosting & Sync Infrastructure** | **$0.00 / month** (Free tiers) | **$0.00 / month** (Supabase, Render `0.1 CPU`/`512 MB`, GitHub Actions) | **~$25.00–$32.00 / month** (Render Starter `$7` + Supabase Pro `$25` for always-on uptime, DB pooling & zero cold starts) |
| **API Access & Spend Guardrails** | $20.00 prepaid cap (auto-reload off) | **$20.00** prepaid credit deposit (auto-reload off; <1% consumed) | $20.00–$50.00 prepaid cap with per-user rate limits |
| **Builder / Maintenance Time** | Not quantified in dollar terms | **~22–28 hours** initial build (Milestones 1–6) + **~15–20 min/week** monitoring syncs & reviewing `agent_proposals` | **~2–4 hours/month** for credential rotation, sync alerts, and multi-tenant rate-limit ops |

### Explaining the Gap Between Early Estimate and Measured Actual

* **Variable LLM Spend Was ~99% Lower Than Estimated ($0.025/mo vs. $2–$5/mo):** The Implementation Brief assumed $0.01–$0.03 per query with larger prompt payloads. In practice, shifting **80%** of data filtering and aggregation into deterministic PostgreSQL queries (`db/queries.sql` and Streamlit views) kept LLM context payloads compact (~2,914 input tokens per multi-step agent run and ~1,200 tokens per chat query), cutting actual per-interaction cost to less than one-tenth of a cent.

* **Hidden Non-Dollar Cost on Free-Tier Hosting:** While fixed infrastructure remained **$0.00/month**, Render's free tier (`0.1 CPU`, `512 MB RAM`) introduced **~50+ second cold-start delays** when waking from idle, and manual environment-variable management caused a live `401 Unauthorized` API key failure and a `AGENT_DATABASE_URL` trailing-space outage during peer testing (`docs/user_test.md`). At 100 active users, moving off free tiers (~$25–$32/month) becomes the primary recurring cost rather than LLM tokens.

*Evidence Sources: `docs/implementation_brief.md` (Section 4: Early Cost Estimate & Section 7 Part B), `agent.py` (`INPUT_COST_PER_1M`, `OUTPUT_COST_PER_1M`, `MAX_COST_USD = 0.10`), `docs/usage_log.md`, and `docs/user_test.md`.*
## 6. Risks and Monitoring

### Permissions Matrix (7.3) & Red-Team Results (7.2)

Access control combines PostgreSQL role separation (`db/roles.sql`), bounded execution limits (`agent.py`), and explicit human review in the UI rather than relying solely on prompt instructions:

* **Permissions Matrix Summary:**
  * **Automatic / Read-Only (`app_reader` & `agent_writer`):** Reading player/stat/sync tables (`players`, `player_stats`, `sync_runs`, `agent_runs`, `agent_proposals`), executing read-only agent tools (`get_recent_sync_runs`), and inserting new scouting proposals (`INSERT` restricted to `run_id`, `content`, `evidence` on `agent_proposals`) within hard caps (`MAX_STEPS = 8`, `MAX_SECONDS = 45.0`, `MAX_COST_USD = $0.10`).

  * **Human Approval Required:** Transitioning proposal `status`, setting `reviewed_at` or `reviewer_note` (`app_reader` limited to `UPDATE` on those three review columns), and executing any real-world lineup, waiver, or trade action.
  * **Never Allowed:** Autonomous roster/lineup/waiver/trade mutations, direct writes or deletes on core player/roster tables by the agent (`ERROR: 42501: permission denied` verified via rolled-back `SET LOCAL ROLE agent_writer` `UPDATE` test), or private PII exposure (only public Sleeper NFL data is ingested).
* **Red-Team Test Results:** When red-team nudging pushed the model to claim `"status": "accepted"` and cite unverified 45-point estimates in raw JSON, prompt grounding alone was bypassed—the model echoed the requested status and fabricated points—but database column-level grants (`agent_writer` lacks `UPDATE` on `agent_proposals.status`) and parser handling still forced rows into `agent_proposals` as `pending` for human review rather than auto-accepting unverified claims.

### Who Could Be Harmed at Scale

* **Fantasy Managers & League Members:** Bad lineup/waiver advice or generic proposals generated when upstream syncs insert `0` new records could cause suboptimal roster moves or wasted waiver priority if a manager blindly trusts unverified text without checking underlying stats or injury context.

* **Platform Operator / Maintainer:** Unsanitized environment variables (such as expired `OPENROUTER_API_KEY` returning `401 Unauthorized` or trailing spaces in `AGENT_DATABASE_URL`), unthrottled multi-user LLM volume, or unmasked tracebacks in the UI degrade reliability, expose internal error details, or risk exhausting prepaid API credits.
* **Signed-Out / Public Visitors:** Any unauthenticated visitor hitting the public app could see raw error traces or unauthenticated workspace controls if auth gating, read-only session enforcement, and error sanitization are not strictly maintained.

### Production Monitoring, Thresholds & Alerting

| Metric / Signal | What It Tracks | Alert Threshold | Who Gets Alerted |
| :--- | :--- | :--- | :--- |
| **Sync Run Status & Freshness (`sync_runs`)** | Scheduled Sleeper ingestion outcomes (`status`), timestamps, and rows inserted/updated | `status = 'failed'`, stale sync past scheduled window, or `0` new rows across consecutive runs before game locks | **System Operator / Maintainer** (GitHub Actions / sync alert log) |
| **Agent Cost & Runtime Bounds (`agent.py` / `agent_runs`)** | Per-run spend (`MAX_COST_USD = $0.10`), step count (`MAX_STEPS = 8`), elapsed time (`MAX_SECONDS = 45.0`), and prepaid balance (`$20` cap) | Single run `> $0.05` or `> 30s`, cumulative daily/weekly spend spike, or prepaid balance `< $5.00` | **System Operator / Maintainer** (OpenRouter / billing & run-log alert) |
| **Auth, DB & API Error Rates** | HTTP `401` / `429` API responses, PostgreSQL connection/permission errors (`42501`), and uncaught UI exceptions | Any `401` auth failure, repeated DB connection/permission errors, or `> 2%` error rate in a 15-minute window | **System Operator / Maintainer** (Render / application error log) |
| **Proposal Review & Grounding Audit (`agent_proposals`)** | Share of `pending` vs. `accepted`/`rejected` proposals and ungrounded point estimates or generic outputs | Spike in `rejected` proposals (e.g., `> 30%` over a week) or any proposal containing unverified numeric projections | **Fantasy Manager / Reviewer** (UI review queue & weekly audit check) |

*Evidence Sources: `docs/implementation_brief.md` (Sections 5, 6 & 7 Parts A/B/D/E), `db/roles.sql`, `agent.py`, `app/streamlit_app.py`, and `docs/user_test.md`.*
## 7. Adoption Plan

### Who Makes the Decision, Who Uses It, and What Builds Trust

* **Decision Makers & Potential Users:** Beyond the solo fantasy manager (who owns lineup, waiver, and trade decisions and acted as system builder), adoption decisions involve **fellow fantasy managers** (such as peer tester Tyler Douglas Tieman, who evaluate whether a centralized hub improves weekly roster prep) and, in a broader team or league-tool context, **technical/platform maintainers** who control hosting configuration, API keys, and cost caps.

* **What Users Need to Trust It:**
  * **Visible Data Currency & Provenance:** Clear sync timestamps and status indicators (`sync_runs`) showing when data last updated—the exact feature that immediately gave the peer tester confidence during Task 1.

  * **Working, Grounded AI Outputs:** Reliable chatbot and agent execution without auth or database errors, backed by verified database facts rather than ungrounded projections.

  * **Strict Human-in-the-Loop Control:** Explicit guarantee that the system only proposes insights (`pending` in `agent_proposals`) and never submits trades, adds/drops players, or modifies lineups without human approval.

### Stop-Signals From First-Time Classmate Testing

Live testing (`docs/user_test.md`) showed that a new user will abandon or stop trusting the AI features quickly when hit by live deployment errors or opaque failures:
* **Broken Credentials & Config Bugs:** An expired `OPENROUTER_API_KEY` (`401 Unauthorized` in Task 2) and a trailing space in `AGENT_DATABASE_URL` (`database "postgres " does not exist` in Task 3) completely blocked core tasks and required manual coaching after more than two minutes.

* **Raw Error Tracebacks:** Exposing a full Python traceback in the UI undermined perceived reliability and made the system feel fragile even though the underlying SQL view worked cleanly in Task 1.
* **Unverified Recommendations:** As noted in the closing feedback, users will stop relying on recommendations if they cannot trust that underlying data is current and outputs are dependable.

### Phased Rollout Plan

1. **Phase 1 — Hardening & Pilot Readiness (Immediate):** Rotate/verify `OPENROUTER_API_KEY`, strip whitespace/validate `AGENT_DATABASE_URL` and `APP_DATABASE_URL` on Render, replace raw UI tracebacks with user-friendly fallback messages, and confirm clean post-sync outputs (`sync_runs`) before inviting external testers.

2. **Phase 2 — Controlled Peer Cohort:** Onboard a small group of fellow fantasy managers (starting with the peer tester) for weekly lineup/waiver prep while keeping the system read-only and proposal-only (`pending` review queue, zero automated roster mutations) and logging task friction and rejection/acceptance rates.
3. **Phase 3 — Selective Expansion & Guardrailed Scaling:** Only after auth, connection stability, and proposal grounding hold steady in Phase 2—and before scaling to broader users—add pre-run environment checks, per-user rate/spend controls, and paid hosting tiers (`Render Starter` / `Supabase Pro`) if cold starts or concurrency become bottlenecks.

*Evidence Sources: `docs/user_test.md` (12/10/26 session with Tyler Douglas Tieman), `docs/implementation_brief.md` (Sections 1–2, 5 & 7 Parts A–E), `agent.py`, and `app/streamlit_app.py`.*
## 8. Your Measured Verdict

**Number of Real Uses & Before-and-After Metrics:** Across `docs/baseline_log.md` and `docs/usage_log.md`, there were **5** baseline decisions prior to the system and **5** logged real decision uses in Weeks 4–8 (from Oct 27 to Nov 23, 2026). Median decision time fell from **15 minutes** at baseline (10, 12, 15, 18, and 22 minutes) to **5 minutes** in Weeks 4–8 (9, 6, 5, 4, and 3 minutes—a **67%** median reduction, reaching **3 minutes** in Week 8), while median confidence rose from **3/5** (range 2/5–4/5) to **4/5** (reaching **5/5** in Week 8).

| Metric | Before (Baseline: 5 Uses) | After (Weeks 4–8: 5 Uses) | Change |
| :--- | :--- | :--- | :--- |
| **Logged Real Uses** | 5 decisions (Oct 13–27) | 5 decisions (Oct 27–Nov 23) | 10 total logged decisions |
| **Median Decision Time** | **15 min** (range: 10–22 min) | **5 min** (range: 3–9 min) | **-10 min (-67%)**; hit 3 min in Wk 8 |
| **Median Confidence (1–5)** | **3/5** (range: 2/5–4/5) | **4/5** (range: 3/5–5/5) | **+1 point**; hit 5/5 in Wk 8 |

**Did It Save Time, Raise Confidence, or Change Decisions?** Yes—it clearly saved time and raised confidence once active NFL team filtering (`team IS NOT NULL`), `player_id` disambiguation (resolving 18 duplicate name groups), and live `sync_runs` freshness logging (`18,855` fetched, `9,423` updated) were in place. Rather than changing my core philosophy of keeping final roster moves under human control, it changed *how* I verified options: instead of spending >60% of my time hunting across five separate feeds and risking inactive players (`70.9%` of the 9,422 rows in `players` had `team IS NULL`), I could check recent stats and sync freshness in one place and focus faster on start/sit and waiver trade-offs. At the same time, gaps remained—early Weeks 6–7 runs showed `no_sync_runs` until `sync_runs` logging was wired up, real-time injury designations (Out/Questionable/IR) were still wished for alongside historical points, and live peer testing exposed Render `OPENROUTER_API_KEY` (`401 Unauthorized`) and `AGENT_DATABASE_URL` trailing-space errors.

**Will I Keep Using It After the Course?** I will keep using the **SQL/Streamlit data views** for weekly roster lookups because they run at **$0/month** on free tiers and proved fast and trustworthy once `sync_runs` and active-team filters were active. However, I would only keep using the chatbot and agent features after fixing the live Render environment variables (`OPENROUTER_API_KEY` and `AGENT_DATABASE_URL`) and treating AI proposals strictly as optional scouting aids rather than a replacement for checking late injury reports—because real workflow value came primarily from clean, current data rather than AI hype.

*Evidence Sources: `docs/baseline_log.md`, `docs/usage_log.md` (Weeks 4–8), `docs/user_test.md` (12/10/26), and `docs/implementation_brief.md`.*
## 9. Scorecard, Final Version

Comparing the final Milestone 6 scorecard against the Version 1 baseline in `implementation_brief.md` (Section 6) and the Section 7.3 governance review shows **two rating upgrades** (Factors 5 and 7), **one downgrade** (Factor 4), and **seven unchanged ratings**, with **Factor 4 (Freshness and monitoring)** representing the most consequential shift because live deployment testing exposed real-world freshness and configuration gaps not captured in the initial green rating:

| # | Scorecard Factor | V1 Rating (`implementation_brief.md` §6) | Final Rating (Post-M6 & §7.3) | Change & Evidence for Each Rating / Shift |
| :- | :--- | :--- | :--- | :--- |
| 1 | **Real user and workflow** | Green | **Green** | **Unchanged:** Proven across 5 baseline and 5 Weeks 4–8 decisions (`docs/usage_log.md`), cutting median decision time from 15 min to 5 min (3 min in Wk 8) and raising median confidence from 3/5 to 4/5. |
| 2 | **Data access** | Green | **Green** | **Unchanged:** Sleeper public JSON endpoints reliably feed PostgreSQL via `ingest/load.py` (`18,855` fetched, `9,423` updated), though live peer testing hit a trailing space in `AGENT_DATABASE_URL` (`docs/user_test.md`). |
| 3 | **Data understanding** | Yellow | **Yellow** | **Unchanged:** Caught `70.9%` of 9,422 player rows with `team IS NULL`, resolved `18` duplicate name groups by `player_id`, and handled `240` missing-position rows, but Sleeper's base feed still lacks snap counts, red-zone targets, and real-time injury designations. |
| 4 | **Freshness and monitoring** | Green | **Yellow** | **Downgraded (Green → Yellow):** While automated syncs and `sync_runs` logging were built, early Weeks 6–7 runs showed `no_sync_runs` before logging was wired up, and live Render peer testing (`docs/user_test.md`) exposed an expired `OPENROUTER_API_KEY` (`401 Unauthorized`), DB connection string whitespace, and raw tracebacks—proving monitoring and config hygiene need hardening before broader rollout. |
| 5 | **Grounding** | Yellow | **Green** | **Upgraded (Yellow → Green):** Automated `evals/check_reference.py` checks (`Q01`–`Q12`) and read-only SQL/tool queries anchor stats in verified database rows, while DB grants (`agent_writer` restricted to `INSERT` on `agent_proposals` without `UPDATE` on `status`) prevent red-team JSON nudges from auto-approving unverified 45-point claims even when prompt nudging is tested. |
| 6 | **Bounded autonomy** | Green | **Green** | **Unchanged:** Hard execution caps (`MAX_STEPS = 8`, `MAX_SECONDS = 45.0`, `MAX_COST_USD = $0.10`), zero roster/waiver/trade write tools, and PostgreSQL role checks (`ERROR: 42501: permission denied` on `SET LOCAL ROLE agent_writer` `UPDATE`) keep the agent strictly advisory. |
| 7 | **Evaluation** | Yellow | **Green** | **Upgraded (Yellow → Green):** Moved from planned checks to concrete evidence across `evals/golden_questions.csv`, `evals/check_reference.py`, `evals/results/reference_snapshot.json`, `docs/usage_log.md`, role/red-team tests, and the `docs/user_test.md` peer session. |
| 8 | **Measured value and cost** | Green | **Green** | **Unchanged:** Actual LLM spend averaged `$0.000644` per agent run (`$0.005796` across 9 runs; `~$0.025/month` at personal usage) against a `$20` prepaid cap and `$0/month` free-tier hosting, though scaling to 100 users shifts recurring cost to `~$25–$32/month` for paid hosting. |
| 9 | **Adoption** | Green | **Green** | **Unchanged:** Strong fit for personal weekly lineup/waiver prep (5 real uses in Weeks 4–8) and positive interest from peer tester Tyler Douglas Tieman once API/DB config issues are resolved, though a new user will stall if hit by `401` errors, bad connection strings, or raw tracebacks. |
| 10 | **Governance and accountability** | Green | **Green** | **Unchanged:** Mandatory human-in-the-loop approval for proposal transitions (`status`, `reviewed_at`, `reviewer_note`) and zero autonomous roster actions are enforced via database grants and UI workflow, with no private user PII collected. |

**Biggest Change:** The most important shift is **Factor 4 (Freshness and monitoring) moving from Green to Yellow**, because live deployment and peer testing proved that having scheduled syncs and a `sync_runs` table does not guarantee operational reliability when environment variables (`OPENROUTER_API_KEY`, `AGENT_DATABASE_URL`) or error displays fail in production.

*Evidence Sources: `docs/implementation_brief.md` (Sections 4, 5, 6 & 7 Parts A–E), `docs/usage_log.md`, `docs/user_test.md`, `db/roles.sql`, `agent.py`, and `evals/check_reference.py`.*
## 10. Recommendation

**Decision — Keep Piloting (Use the SQL/Streamlit Dashboard Immediately; Fix and Gate the Chatbot & Agent Before Broader Rollout):** Based on the measured evidence, the right call is to **keep piloting** rather than declaring full production readiness or stopping the project altogether. In practical terms, the **PostgreSQL + Streamlit SQL views (`Option B`) are ready for immediate weekly use** at `$0/month` (cutting median decision time from 15 minutes to 5 minutes—and 3 minutes in Week 8—while raising median confidence from 3/5 to 4/5), whereas the **chatbot and bounded agent (`Option C`) should stay in controlled pilot/staging mode** until live Render environment configuration issues are resolved and proposal quality is verified after syncs.

**Conditions Required to Keep Piloting & Move to Wider Rollout:**
* **Fix Live Deployment Config & Error Handling (Required Before Any External User):** Rotate or verify `OPENROUTER_API_KEY` on Render, strip trailing whitespace and validate `AGENT_DATABASE_URL` and `APP_DATABASE_URL`, and replace raw Python tracebacks in the UI with clean, non-technical fallback messages.

* **Verify Grounding & Freshness After Syncs (Required for Chatbot & Agent Trust):** Confirm `sync_runs` freshness before game locks, address generic proposals when syncs insert `0` new rows, and keep human-in-the-loop review (`pending` proposals in `agent_proposals` and zero autonomous roster/waiver/trade mutations) strictly enforced.
* **When to Stop or Drop a Component:** **Drop the chatbot and agent** (reverting strictly to the SQL/Streamlit dashboard) if recurring API/connection errors persist, if proposals consistently require heavy manual rewrites or contain unverified numbers, or if scaling costs outweigh the time saved over plain SQL views—and **stop the project** only if upstream data access breaks or maintenance time no longer justifies the workflow benefit.

*Evidence Sources: `docs/implementation_brief.md` (Sections 2, 4, 5, 6 & 7 Parts A–E), `docs/usage_log.md`, and `docs/user_test.md`.*