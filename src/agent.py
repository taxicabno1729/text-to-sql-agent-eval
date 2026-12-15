"""Agent loop: generate -> validate -> execute -> repair (bounded retries)."""
from __future__ import annotations

import sqlite3
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from src import generator
from src.guardrails import enforce_limit, execute_readonly, validate_sql

MAX_RETRIES = 2


@dataclass
class AgentResult:
    question: str
    sql: str | None = None
    rows: list[tuple[Any, ...]] = field(default_factory=list)
    valid: bool = False
    rejected: bool = False
    error: str | None = None
    intent: str = "no_match"
    attempts: int = 0
    repaired: bool = False
    latency_ms: float = 0.0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["rows"] = [list(r) for r in self.rows]
        return d


def run_agent(question: str, db_path: str, max_retries: int = MAX_RETRIES) -> AgentResult:
    start = time.perf_counter()
    sql, intent = generator.generate(question)
    res = AgentResult(question=question, intent=intent)

    if sql is None:
        res.error = "no_match"
        res.latency_ms = (time.perf_counter() - start) * 1000
        return res

    res.sql = sql
    for attempt in range(max_retries + 1):
        res.attempts = attempt + 1
        ok, reason = validate_sql(sql)
        if not ok:
            res.rejected = True
            res.error = f"rejected:{reason}"
            if attempt < max_retries:
                new_sql = generator.repair(question, sql, reason)
                if new_sql is None:
                    break
                sql = res.sql = new_sql
                res.repaired = True
                continue
            res.latency_ms = (time.perf_counter() - start) * 1000
            return res

        try:
            rows = execute_readonly(db_path, enforce_limit(sql))
        except sqlite3.Error as exc:
            res.error = f"execution_error:{type(exc).__name__}"
            if attempt < max_retries:
                new_sql = generator.repair(question, sql, str(exc))
                if new_sql is None:
                    break
                sql = res.sql = new_sql
                res.repaired = True
                continue
            res.latency_ms = (time.perf_counter() - start) * 1000
            return res

        res.rows = rows
        res.valid = True
        res.error = None
        res.latency_ms = (time.perf_counter() - start) * 1000
        return res

    res.latency_ms = (time.perf_counter() - start) * 1000
    return res
