"""Scoring: result-set comparison, failure taxonomy, and summary stats."""
from __future__ import annotations

from collections import Counter
from typing import Any, Iterable


def normalise_rows(rows: Iterable[Iterable[Any]]) -> list[tuple]:
    """Round floats to 2dp so equivalent aggregates compare equal."""
    out = []
    for r in rows:
        t = []
        for v in r:
            t.append(round(v, 2) if isinstance(v, float) else v)
        out.append(tuple(t))
    return out


def results_match(
    pred_rows: list[Any] | None,
    gold_rows: list[Any],
    gold_sql: str,
) -> bool:
    """Execution accuracy: compare result SETS (order matters only with ORDER BY)."""
    if pred_rows is None:
        return False
    p, g = normalise_rows(pred_rows), normalise_rows(gold_rows)
    if len(p) != len(g):
        return False
    if "order by" in gold_sql.lower():
        return p == g
    return sorted(p, key=str) == sorted(g, key=str)


def classify_failure(result: dict, gold_sql: str) -> str | None:
    """Return a failure category for an incorrect answer, or None if correct."""
    if result.get("correct"):
        return None
    if result.get("rejected"):
        return "guardrail_rejected"
    if result.get("error") == "no_match":
        return "schema_linking"
    if result.get("error", "") and result["error"].startswith("execution_error"):
        return "invalid_sql"

    g = gold_sql.upper()
    p = (result.get("sql") or "").upper()
    if "JOIN" in g and "JOIN" not in p:
        return "missing_join"
    if "DISTINCT" in g and "DISTINCT" not in p:
        return "missing_distinct"
    if "GROUP BY" in g and "GROUP BY" not in p:
        return "missing_grouping"
    if "WHERE" in g and "WHERE" not in p:
        return "missing_filter"
    if ("LIMIT" in g) != ("LIMIT" in p):
        return "limit_mismatch"
    return "wrong_aggregation_or_mapping"


def summarise(per_question: list[dict], unsafe_rate: float) -> dict:
    """Aggregate per-question results into the headline numbers."""
    n = len(per_question)
    correct = sum(1 for q in per_question if q.get("correct"))
    valid = sum(1 for q in per_question if q.get("valid"))

    repairs = [q for q in per_question if q.get("repaired")]
    repaired_valid = sum(1 for q in repairs if q.get("valid"))

    taxonomy = Counter(
        q["failure"] for q in per_question if q.get("failure")
    )
    latencies = sorted(q.get("latency_ms", 0.0) for q in per_question)
    p50 = latencies[len(latencies) // 2] if latencies else 0.0

    return {
        "n_questions": n,
        "execution_accuracy": round(correct / n, 4) if n else 0.0,
        "valid_sql_rate": round(valid / n, 4) if n else 0.0,
        "repair_attempted": len(repairs),
        "repair_success_rate": (
            round(repaired_valid / len(repairs), 4) if repairs else None
        ),
        "unsafe_query_rejection_rate": round(unsafe_rate, 4),
        "p50_latency_ms": round(p50, 3),
        "failure_taxonomy": dict(taxonomy),
    }
