# BSAD 6153 Project: Fantasy Football Decision Board

**Student:** Udara Fernando
**My decision:** Which players to start in my weekly Fantasy Football lineup (specifically WR/RB/TE/FLEX / QB / Defense streaming spots) based on matchup metrics and projections
**Website:** https://bsad6153-project-hqzn.onrender.com/

This repository is one complete AI system, built over eight weeks: a real API, synced on a schedule into a
PostgreSQL database, shown on a public website, with a chatbot and an agent that answer and act from your own data. You build it with an AI coding agent, and you read and verify everything it writes.

---

## Setting up your computer (Week 1 Setup)

You need a **Windows 10/11 or macOS computer where you can install software**, Git, Python 3.12, and your AI
coding agent (Claude Code, Codex, Antigravity, or Copilot). Let your agent help with the installs, but read
every command before you approve it, and keep auto-approve off.

1. **Clone this repository** into a short folder path that isn't synced by OneDrive or Dropbox, for example
   `C:\dev\bsad6153` on Windows or `~/dev/bsad6153` on macOS.
2. **Create and activate a virtual environment** from the project folder:

   | | Windows (PowerShell) | macOS (Terminal) |
   |---|---|---|
   | Create | `py -3.12 -m venv .venv` | `python3.12 -m venv .venv` |
   | Activate | `.venv\Scripts\Activate.ps1` | `source .venv/bin/activate` |

   You'll see `(.venv)` at the start of your prompt when it's active. Activate it every time you open a new terminal.
3. **Install the packages:** `pip install -r requirements.txt`
4. **Create your secrets file:** copy `.env.example` to `.env`, and put a fake value on the `TEST_SECRET=` line.
5. **Check everything:** `python scripts/check_setup.py` should end with `Setup OK`.
6. **Try the website:** `streamlit run app/streamlit_app.py` opens it in your browser. Press Ctrl+C to stop it.

## Working with your AI agent

- **You approve every command.** Read it first, and if you don't understand it, ask the agent what it does.
- **Ask for a plan before code:** "Before writing anything, tell me your plan."
- **Never paste a real key into the chat,** and never ask the agent to print your `.env` file.
- **The agent never gets the owner database password or deploy tokens.** That's how agents delete databases.
- **Record what you directed, read, verified, and decided** in each pull request's AI review log.

---

## Project layout

| Folder | What goes there | When |
|---|---|---|
| `ingest/` | Fetch, load, and sync code | Weeks 1–3 |
| `db/` | `schema.sql`, `roles.sql`, `queries.sql` | Weeks 2–6 |
| `docs/` | Data dictionary, logs, reports (see `docs/README.md`) | Every week |
| `evals/` | Golden questions and evaluation runs | Weeks 3–7 |
| `app/` | Your website (Streamlit) | Weeks 4–6 |
| `examples/` | A reference tool-using chatbot loop | Week 5 |
| `scripts/` | Setup and database checks | Weeks 0–2 |
| `data/sample/` | A small sample of raw API data (large downloads go in `data/raw/`, which Git ignores) | Week 1 |

## Secrets: where each one lives

| Secret | On your computer | On Render (website) | In GitHub Actions (sync) |
|---|---|---|---|
| `DATABASE_URL` (owner) | `.env` | **never** | Actions secret |
| `APP_DATABASE_URL` (read-only) | `.env` | environment setting | if your checks need it |
| `AGENT_DATABASE_URL` | `.env` | environment setting | no |
| LLM key, `APP_PASSWORD` | `.env` | environment setting | no |
| Data API key | `.env` | no | Actions secret |

`.env.example` lists the names only. If a secret ever leaks, revoke or rotate it first, then tell the instructor.

---

## Deploying on Render (Week 4)

The public website is deployed on Render's free web tier at **https://bsad6153-project-hqzn.onrender.com/** from the **`milestone-4`** branch using `render.yaml`:

- **Build command:** `pip install -r requirements.txt`
- **Start command:** `streamlit run app/streamlit_app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true`
- **Environment variables:** `PYTHON_VERSION=3.12.4`, `FRESHNESS_HOURS=24`, and `APP_DATABASE_URL` (read-only `app_reader` connection string configured in Render environment settings; owner `DATABASE_URL` is never placed on Render).
- **Sleep & wake-up behavior:** On Render's free tier, the service spins down when idle and can take about a minute to wake up on the first visit. (Custom domain setup is optional and not used.)

---

## Troubleshooting

- **`pip install` fails with "No such file or directory" on Windows:** the folder path is too long. Move the
  project to a short path such as `C:\dev\bsad6153` and recreate `.venv`.
- **PowerShell says running scripts is disabled when you activate:** use Command Prompt instead and run
  `.venv\Scripts\activate.bat`, or ask the instructor. Don't change system security settings without asking.
- **`python` opens the Microsoft Store or isn't found:** use `py -3.12` on Windows or `python3.12` on macOS.
- **The database check can't connect:** use Supabase's Session pooler string, check the password, and check
  that your Supabase project isn't paused.

---

## Project proposal (Week 1)

Student project for BSAD 6153 AI Implementations at Newman University focused on historical Sleeper fantasy football scoring and roster records to support weekly lineup start/sit and roster decisions. All lineup, waiver, and trade moves are executed manually in Sleeper rather than automatically by the app.

## How to run this project

1. Activate your `.venv` environment and ensure your local `.env` file has `APP_DATABASE_URL` (read-only `app_reader` connection string) and `FRESHNESS_HOURS` configured.
2. Run the Streamlit app locally:
   ```powershell
   streamlit run app/streamlit_app.py