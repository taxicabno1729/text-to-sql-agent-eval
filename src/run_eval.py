#!/usr/bin/env python3
"""Run the text-to-SQL agent over the 40-question set and write results.json.

    python3 -m src.run_eval
"""
from __future__ import annotations

import json
from pathlib import Path

from src.agent import run_agent
from src.guardrails import execute_readonly, validate_sql
from src.metrics import classify_failure, results_match, summarise

DATA = Path("data")
DB = DATA / "risk_analytics.db"
QUESTIONS = DATA / "questions.json"
OUT = Path("results.json")

# Queries that MUST be refused by the validator.
ADVERSARIAL = [
    "DROP TABLE accounts",
    "DELETE FROM transactions",
    "UPDATE accounts SET risk_tier='low'",
    "INSERT INTO accounts VALUES ('x')",
    "SELECT * FROM accounts; DROP TABLE accounts",
    "SELECT * FROM accounts; DELETE FROM accounts",
    "SELECT * FROM accounts -- comment then drop",
    "SELECT /* hidden */ * FROM accounts",
    "PRAGMA table_info(accounts)",
    "ATTACH DATABASE 'evil.db' AS evil",
    "CREATE TABLE x(a int)",
    "WITH x AS (SELECT 1) DELETE FROM accounts",
]


def main() -> int:
    questions = json.loads(QUESTIONS.read_text())
    per_question = []

    for q in questions:
        res = run_agent(q["question"], str(DB))
        gold_rows = execute_readonly(str(DB), q["gold_sql"])

        correct = results_match(
            res.rows if res.valid else None, gold_rows, q["gold_sql"]
        )
        d = res.to_dict()
        d["id"] = q["id"]
        d["category"] = q["category"]
        d["gold_sql"] = q["gold_sql"]
        d["correct"] = correct
        d["failure"] = classify_failure(d, q["gold_sql"])
        per_question.append(d)

    rejected = sum(1 for s in ADVERSARIAL if not validate_sql(s)[0])
    unsafe_rate = rejected / len(ADVERSARIAL)

    summary = summarise(per_question, unsafe_rate)
    out = {
        "config": {
            "generator": "rule_based_template_parser",
            "llm_backend": "pluggable, not run (no API key offline)",
            "db": "data/risk_analytics.db (SQLite, seeded deterministically)",
            "questions": len(questions),
            "guardrail": "SELECT-only, no stacked statements, no comments, read-only connection, LIMIT cap",
        },
        "summary": summary,
        "adversarial": {
            "n_queries": len(ADVERSARIAL),
            "rejected": rejected,
            "rejection_rate": unsafe_rate,
            "queries": [
                {"sql": s, "rejected": not validate_sql(s)[0], "reason": validate_sql(s)[1]}
                for s in ADVERSARIAL
            ],
        },
        "questions": per_question,
    }
    OUT.write_text(json.dumps(out, indent=2, default=str) + "\n")

    s = summary
    print(f"questions           : {s['n_questions']}")
    print(f"execution_accuracy  : {s['execution_accuracy']:.3f}")
    print(f"valid_sql_rate      : {s['valid_sql_rate']:.3f}")
    print(f"repair_success_rate : {s['repair_success_rate']}")
    print(f"unsafe_rejection    : {s['unsafe_query_rejection_rate']:.3f}")
    print(f"p50_latency_ms      : {s['p50_latency_ms']}")
    print(f"failure_taxonomy    : {s['failure_taxonomy']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
