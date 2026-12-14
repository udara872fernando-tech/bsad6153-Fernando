# Milestone 5 vs. Milestone 6 Summary

| Dimension | Milestone 5 | Milestone 6 (`milestone-6`) |
|---|---|---|
| **Eval setup** | Chatbot eval script & `m5.csv` | `check_reference.py` + `results/reference_snapshot.json` (updated `2026-12-08`) |
| **Workflow** | Single-turn / chat Q&A | Bounded agent loop (`MAX_STEPS = 8`, `MAX_COST_USD = $0.10`, `MAX_SECONDS = 45.0`) |
| **Persistence** | Chat / eval outputs | `agent_runs` (steps, tokens, cost) + `agent_proposals` (`content`, `evidence`, review fields) |
| **Write guardrails** | Read / Q&A focus | `agent_writer` limited to `INSERT (run_id, content, evidence)`; human accept/reject review |

## Proudest Change
- **Database role boundary (`db/roles.sql`):** Enforces least privilege in PostgreSQL so `agent_writer` can only insert new proposals (`run_id`, `content`, `evidence`) and cannot update proposal `status`—keeping approval strictly in human review.