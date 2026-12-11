-- 1. Ensure data tables track when a record actually changes (Part B)
ALTER TABLE players ADD COLUMN IF NOT EXISTS last_updated_at TIMESTAMPTZ DEFAULT NOW();
ALTER TABLE rosters ADD COLUMN IF NOT EXISTS last_updated_at TIMESTAMPTZ DEFAULT NOW();
ALTER TABLE player_stats ADD COLUMN IF NOT EXISTS last_updated_at TIMESTAMPTZ DEFAULT NOW();

-- 2. Create the sync_runs logging table (Part C)
CREATE TABLE IF NOT EXISTS sync_runs (
    run_id SERIAL PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    status TEXT NOT NULL CHECK (status IN ('success', 'partial', 'failed')),
    records_fetched INTEGER DEFAULT 0,
    records_inserted INTEGER DEFAULT 0,
    records_updated INTEGER DEFAULT 0,
    error_message TEXT,
    trigger TEXT NOT NULL CHECK (trigger IN ('schedule', 'manual'))
);

-- 3. Milestone 6 Part B: Agent runs & proposals tables
CREATE TABLE IF NOT EXISTS agent_runs (
    agent_run_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at  TIMESTAMPTZ,
    status       TEXT NOT NULL DEFAULT 'running'
                 CHECK (status IN ('running', 'completed', 'failed', 'stopped_limit', 'declined')),
    goal         TEXT NOT NULL,
    steps        JSONB NOT NULL DEFAULT '[]'::jsonb,
    tokens_in    INTEGER NOT NULL DEFAULT 0 CHECK (tokens_in >= 0),
    tokens_out   INTEGER NOT NULL DEFAULT 0 CHECK (tokens_out >= 0),
    cost_usd     NUMERIC(10, 6) NOT NULL DEFAULT 0.000000 CHECK (cost_usd >= 0)
);

CREATE TABLE IF NOT EXISTS agent_proposals (
    proposal_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id        BIGINT NOT NULL REFERENCES agent_runs(agent_run_id) ON DELETE CASCADE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    content       TEXT NOT NULL,
    evidence      JSONB NOT NULL DEFAULT '{}'::jsonb,
    status        TEXT NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending', 'accepted', 'rejected')),
    reviewed_at   TIMESTAMPTZ,
    reviewer_note TEXT
);