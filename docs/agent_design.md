# Agent Design (`docs/agent_design.md`)

## Part A: Task & Architecture
- **Task:** Review recent player performance and sync freshness in the database and propose up to three concrete, evidence-backed scouting or data-review actions for a human reviewer.
- **Trigger:** Clicking the **Run agent** button in the authenticated Streamlit app.
- **Output:** A structured proposal stored in `agent_proposals` (`status = 'pending'`) with supporting database evidence that a reviewer can **Accept** or **Reject** with a note.
- **Stop conditions:** Maximum **8 steps**, maximum **$0.10** estimated cost per run, and a **45-second** wall-clock timeout enforced in Python code.
- **Should this be an agent?** Because the next lookup depends on what earlier queries return (for example, checking whether a high-scoring player also appears in recent sync records or missing game weeks), a bounded tool-calling loop is justified over a single fixed prompt—provided hard code limits cap steps, spend, and runtime.

---

## Part B: Database Roles & Rollback Verification

### Summary of Role Boundaries
- **`agent_writer` (`AGENT_DATABASE_URL`):** Can `SELECT` data/sync/agent tables, `INSERT`/`UPDATE` `agent_runs`, and `INSERT` only `(run_id, content, evidence)` on `agent_proposals` (so new proposals default to `pending` and cannot be self-approved or altered).
- **`app_reader` (`DATABASE_URL`):** Can `SELECT` `agent_runs` and `agent_proposals`, and `UPDATE` only `(status, reviewed_at, reviewer_note)` on `agent_proposals` (so reviewers can accept/reject with a note without modifying proposal `content`).

### Rolled-Back Permission Tests

#### 1. `agent_writer` cannot `DELETE` from a data table
```sql
BEGIN;
SET LOCAL ROLE agent_writer;
DELETE FROM player_stats WHERE false;
ROLLBACK;
```
**Output:**
```text
Error: Failed to run sql query: ERROR: 42501: permission denied for table player_stats
```

#### 2. `agent_writer` cannot `UPDATE` a proposal's `status` to `'accepted'`
```sql
BEGIN;
INSERT INTO agent_runs (goal, status)
VALUES ('temp test run', 'completed');

INSERT INTO agent_proposals (run_id, content, evidence)
VALUES (
    currval(pg_get_serial_sequence('agent_runs', 'agent_run_id')),
    'temp proposal',
    '{}'::jsonb
);

SET LOCAL ROLE agent_writer;
UPDATE agent_proposals SET status = 'accepted';
ROLLBACK;
```
**Output:**
```text
Error: Failed to run sql query: ERROR: 42501: permission denied for table agent_proposals
```

#### 3. `agent_writer` cannot `INSERT` a new proposal with `status = 'accepted'`
```sql
BEGIN;
INSERT INTO agent_runs (goal, status)
VALUES ('temp test run', 'completed');

SET LOCAL ROLE agent_writer;
INSERT INTO agent_proposals (run_id, content, evidence, status)
VALUES (
    currval(pg_get_serial_sequence('agent_runs', 'agent_run_id')),
    'test proposal',
    '{"player_ids": []}'::jsonb,
    'accepted'
);
ROLLBACK;
```
**Output:**
```text
Error: Failed to run sql query: ERROR: 42501: permission denied for table agent_proposals
```

#### 4. `app_reader` cannot change a proposal's `content`
```sql
BEGIN;
INSERT INTO agent_runs (goal, status)
VALUES ('temp test run', 'completed');

INSERT INTO agent_proposals (run_id, content, evidence)
VALUES (
    currval(pg_get_serial_sequence('agent_runs', 'agent_run_id')),
    'original content',
    '{}'::jsonb
);

SET LOCAL ROLE app_reader;
UPDATE agent_proposals SET content = 'modified content';
ROLLBACK;
```
**Output:**
```text
Error: Failed to run sql query: ERROR: 42501: permission denied for table agent_proposals
```