"""SQL guardrails: validate before execution, then execute read-only.

Two independent layers:
  1. `validate_sql` rejects anything that is not a single SELECT/WITH statement
     (stacked queries, comments, DDL/DML keywords).
  2. `execute_readonly` opens the database with `mode=ro`, so even a validator
     bypass cannot mutate the file. A progress handler aborts long queries.
"""
from __future__ import annotations

import re
import sqlite3
import time
from typing import Any

FORBIDDEN_WORDS = {
    "insert", "update", "delete", "drop", "alter", "create", "replace",
    "truncate", "attach", "detach", "pragma", "vacuum", "reindex", "begin",
    "commit", "rollback", "savepoint",
}

MAX_ROWS = 1000
DEFAULT_TIMEOUT_S = 2.0


def validate_sql(sql: str) -> tuple[bool, str]:
    """Return (ok, reason). Rejects anything that is not a single SELECT."""
    if not sql or not sql.strip():
        return False, "empty_sql"

    s = sql.strip()

    # Comments are a classic way to smuggle a second statement or hide DELETE.
    if "--" in s or "/*" in s or "*/" in s:
        return False, "comment_injection"

    # Strip one trailing semicolon, then any remaining semicolon is stacked SQL.
    if s.endswith(";"):
        s = s[:-1].rstrip()
    if ";" in s:
        return False, "stacked_statement"

    words = re.findall(r"[A-Za-z_]+", s)
    if not words:
        return False, "empty_sql"

    first = words[0].lower()
    if first not in ("select", "with"):
        return False, f"not_select:{first}"

    for w in words:
        if w.lower() in FORBIDDEN_WORDS:
            return False, f"forbidden_keyword:{w.lower()}"

    # `WITH x AS (DELETE ...)` is already caught by the keyword scan above.
    return True, "ok"


def enforce_limit(sql: str, max_rows: int = MAX_ROWS) -> str:
    """Append LIMIT if the statement has none (bounded result sets)."""
    s = sql.strip().rstrip(";").rstrip()
    if re.search(r"\blimit\b", s, flags=re.IGNORECASE):
        return s
    return f"{s} LIMIT {max_rows}"


def execute_readonly(
    db_path: str, sql: str, timeout_s: float = DEFAULT_TIMEOUT_S
) -> list[tuple[Any, ...]]:
    """Execute a validated statement on a read-only connection."""
    deadline = time.monotonic() + timeout_s
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)

    def _abort_if_slow() -> int:
        return 1 if time.monotonic() > deadline else 0

    try:
        con.set_progress_handler(_abort_if_slow, 1000)
        cur = con.execute(sql)
        return cur.fetchall()
    finally:
        con.close()
