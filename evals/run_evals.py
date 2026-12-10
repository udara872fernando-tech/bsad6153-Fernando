"""Evaluation runner for BSAD 6153 Milestone 5 (Part D).

Runs every golden question from evals/golden_questions.csv through run_chatbot(...)
directly (not via Streamlit), executes reference_sql via APP_DATABASE_URL when present,
pauses between questions, retries on rate limits (429), and writes evals/results/m5.csv
with blank grade and grade_reason columns for manual grading.
"""

from __future__ import annotations

import csv
import json
import os
import time
from pathlib import Path
from typing import Any

import psycopg
from dotenv import load_dotenv
from openai import RateLimitError

from app.chatbot import run_chatbot

load_dotenv()

GOLDEN_CSV_PATH = Path("evals/golden_questions.csv")
OUTPUT_CSV_PATH = Path("evals/results/m5.csv")

PAUSE_BETWEEN_QUESTIONS_SEC = float(os.environ.get("EVAL_PAUSE_SEC", "1.5"))
MAX_RATE_LIMIT_RETRIES = 3


def _run_reference_sql(sql_text: str | None) -> str:
    if not sql_text or not sql_text.strip():
        return "N/A (no reference_sql / expected decline)"
    db_url = os.environ.get("APP_DATABASE_URL", "").strip()
    if not db_url:
        return "N/A (APP_DATABASE_URL not set)"
    try:
        with psycopg.connect(db_url, connect_timeout=10) as conn:
            cur = conn.execute(sql_text.strip())
            if cur.description is None:
                return "OK (no rows returned)"
            cols = [c.name for c in cur.description]
            rows = cur.fetchall()
            preview_rows = [dict(zip(cols, r)) for r in rows[:10]]
            return json.dumps(
                {"row_count": len(rows), "preview": preview_rows},
                default=str,
            )
    except Exception as exc:
        return f"ERROR: {exc}"


def _call_chatbot_with_retry(question: str):
    last_result = None
    for attempt in range(1, MAX_RATE_LIMIT_RETRIES + 1):
        try:
            result = run_chatbot(question=question, session_messages_count=0, history=None)
            if result.error_type == "rate_limit" and attempt < MAX_RATE_LIMIT_RETRIES:
                backoff = PAUSE_BETWEEN_QUESTIONS_SEC * (2**attempt)
                print(f"    Rate limit hit; sleeping {backoff:.1f}s before retry {attempt + 1}...")
                time.sleep(backoff)
                last_result = result
                continue
            return result
        except RateLimitError:
            backoff = PAUSE_BETWEEN_QUESTIONS_SEC * (2**attempt)
            print(f"    RateLimitError; sleeping {backoff:.1f}s before retry {attempt + 1}...")
            time.sleep(backoff)
    return last_result


def main() -> None:
    if not GOLDEN_CSV_PATH.exists():
        raise FileNotFoundError(f"Missing {GOLDEN_CSV_PATH}")

    OUTPUT_CSV_PATH.parent.mkdir(parents=True, exist_ok=True)

    with GOLDEN_CSV_PATH.open("r", encoding="utf-8", newline="") as f:
        golden_rows = list(csv.DictReader(f))

    fieldnames = [
        "id",
        "question",
        "category",
        "correct_behavior",
        "answer",
        "tools_called",
        "tool_args",
        "row_counts",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "cost_usd",
        "response_time_sec",
        "error_type",
        "reference_result",
        "grade",
        "grade_reason",
    ]

    out_rows: list[dict[str, Any]] = []
    total_q = len(golden_rows)

    for idx, row in enumerate(golden_rows, start=1):
        q_id = row.get("id", f"Q{idx:02d}").strip()
        question = row.get("question", "").strip()
        category = row.get("category", "").strip()
        ref_sql = row.get("reference_sql", "").strip()
        correct_behavior = row.get("correct_behavior", "").strip()

        print(f"[{idx}/{total_q}] Running {q_id}: {question}")
        chat_res = _call_chatbot_with_retry(question)
        ref_res = _run_reference_sql(ref_sql)

        tools_called = [t.tool_name for t in chat_res.tool_calls]
        tool_args = [t.arguments for t in chat_res.tool_calls]
        row_counts = [t.row_count for t in chat_res.tool_calls]

        out_rows.append(
            {
                "id": q_id,
                "question": question,
                "category": category,
                "correct_behavior": correct_behavior,
                "answer": chat_res.answer,
                "tools_called": json.dumps(tools_called, default=str),
                "tool_args": json.dumps(tool_args, default=str),
                "row_counts": json.dumps(row_counts, default=str),
                "input_tokens": chat_res.input_tokens,
                "output_tokens": chat_res.output_tokens,
                "total_tokens": chat_res.total_tokens,
                "cost_usd": chat_res.cost_usd,
                "response_time_sec": chat_res.response_time_sec,
                "error_type": chat_res.error_type or "",
                "reference_result": ref_res,
                "grade": "",
                "grade_reason": "",
            }
        )

        if idx < total_q and PAUSE_BETWEEN_QUESTIONS_SEC > 0:
            time.sleep(PAUSE_BETWEEN_QUESTIONS_SEC)

    with OUTPUT_CSV_PATH.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(out_rows)

    print(f"Saved {len(out_rows)} evaluation rows to {OUTPUT_CSV_PATH}")


if __name__ == "__main__":
    main()