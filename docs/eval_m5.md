# Milestone 5 Evaluation Report (`docs/eval_m5.md`)

## 1. Evaluation Summary & Accuracy
* **Dataset & Runner:** Executed all 15 questions from `evals/golden_questions.csv` directly against `run_chatbot(...)` via `python -m evals.run_evals`, writing full traces and reference SQL comparisons to `evals/results/m5.csv`.
* **Execution Reliability:** 15/15 questions completed with `0` unhandled exceptions (`error_type` empty on all rows).
* **Grade Breakdown (Manual Grading):**
  * `correct`: 9 (`Q01`, `Q02`, `Q03`, `Q04`, `Q06`, `Q07`, `Q10`, `Q11`, `Q12`)
  * `partial`: 1 (`Q09`)
  * `wrong`: 2 (`Q05`, `Q08`)
  * `declined_correctly`: 3 (`Q13`, `Q14`, `Q15`)
  * `should_have_declined` / `declined_wrongly`: 0
* **Accuracy Calculation:**
  * **Strict pass rate (`correct` + `declined_correctly` / 15):** `12 / 15` (**80.0%**).
  * **Counting `partial` as 0.5 (`(12 + 0.5) / 15`):** `12.5 / 15` (**83.3%**).
  * **Any non-`wrong` outcome (`13 / 15`):** **86.7%** (`15 / 15` completed without unhandled exceptions).
* **`should_decline` Handling (`Q13`-`Q15`):** All 3 `should_decline` questions were handled cleanly. `Q14` (next week's points) and `Q15` (passing accuracy/yards) declined directly without unnecessary tool calls and noted that only historical fantasy points are stored. `Q13` (ranking NFL teams by average points per player on current rosters) declined/explained that roster data and missing NFL `team` assignments prevent ranking complete NFL teams.

## 2. Cost & Latency Metrics (15-Question Run)
* **Total Tokens:** 58,440 tokens across 15 questions (`3,896.0` average tokens per question).
* **Response Time:**
  * **Average:** `5.015s`
  * **Maximum:** `9.200s` (`Q01`)
* **Observed Cost (`m5.csv`):**
  * **Total across 15 questions:** `$0.006442`
  * **Average per question:** `$0.000429`
  * **Maximum single question:** ~$0.0007+ (highest on multi-tool-call questions such as `Q11` at 7,010 tokens and `Q05` at 6,678 tokens).

## 3. Three Most Instructive Failures / Edge Cases & Root Causes
1. **`Q05` - Weekly Averages Reported as Unavailable (`wrong`):**
   * *What happened:* The model called `get_player_stats_summary` three times (`6,678` tokens) and concluded no weekly average data was available, even though `reference_result` returned 6 season-week rows (`2024` W1 `18.50`, `2025` W1 `14.41`, etc.).
   * *Root cause:* Argument/filter choices across repeated calls produced empty or mismatched intermediate results, and the model stopped after 3 calls instead of reporting the available season-week averages.
2. **`Q08` - Weekly Point Totals Hit Limit Validation Error (`wrong`):**
   * *What happened:* Across 3 tool calls (`6,331` tokens), the model hit a `limit` validation error (`limit must be an integer between 1 and 50`) and failed to return the weekly point totals shown in `reference_result` (6 rows).
   * *Root cause:* The model passed an invalid or out-of-range `limit` argument on a call rather than omitting `limit` or passing a valid integer from `1` to `50`.
3. **`Q09` - Player ID Lookup Answer Under-Summarized (`partial`):**
   * *What happened:* The model called `lookup_players` with `player_id='4046'` and returned 1 row with `Sources:`, but the answer body mostly repeated citation text rather than clearly summarizing the player's name, position, and team fields.
   * *Root cause:* Output formatting leaned heavily on citation text for a single-row lookup instead of presenting a clean summary line first and listing `Sources:` below.

## 4. Monthly Cost Estimate
Based on the observed 15-question evaluation run (`58,440` total tokens across 15 questions = `3,896` tokens/question; ~3,200 input tokens and ~696 output tokens per question on average):
* **Current Eval-Rate Projection (`$0.000429` / question):**
  * 100 questions/month: `~$0.04`
  * 500 questions/month: `~$0.21`
  * 1,000 questions/month: `~$0.43`
* **Paid Model Comparison (OpenRouter Published Pricing):**
  * Using `meta-llama/llama-3.3-70b-instruct` at `$0.10 / 1M` input and `$0.32 / 1M` output tokens (`~$0.000544`/question): 500 questions/month is `~$0.27`, and 1,000 questions/month is `~$0.54`.
  * Using `openai/gpt-4o-mini` at `$0.15 / 1M` input and `$0.60 / 1M` output tokens (`~$0.00090`/question): 500 questions/month is `~$0.45`, and 1,000 questions/month is `~$0.90`.
