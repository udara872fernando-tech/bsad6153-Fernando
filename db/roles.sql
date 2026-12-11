-- Create agent_writer role (set password in SQL editor, not in this file)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agent_writer') THEN
        CREATE ROLE agent_writer LOGIN;
    END IF;
END
$$;

-- agent_writer: read data/sync/agent tables; write agent_runs; insert ONLY 3 columns on agent_proposals
GRANT USAGE ON SCHEMA public TO agent_writer;
GRANT SELECT ON TABLE players, player_stats, sync_runs, agent_runs, agent_proposals TO agent_writer;
GRANT INSERT, UPDATE ON TABLE agent_runs TO agent_writer;
GRANT INSERT (run_id, content, evidence) ON TABLE agent_proposals TO agent_writer;

-- app_reader: read agent tables and update ONLY review fields on agent_proposals
GRANT SELECT ON TABLE agent_runs, agent_proposals TO app_reader;
GRANT UPDATE (status, reviewed_at, reviewer_note) ON TABLE agent_proposals TO app_reader;