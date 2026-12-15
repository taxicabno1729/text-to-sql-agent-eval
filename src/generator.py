"""Rule-based text-to-SQL generator (offline baseline).

This is NOT an LLM. It is a keyword/template parser that turns a question into
a SQL skeleton. It exists so the harness has a deterministic, offline baseline
with real (modest) accuracy and a meaningful failure taxonomy. An LLM backend
can be plugged in behind the same `generate()` interface — see README.

`generate(question)` returns (sql | None, intent). It never sees gold SQL.
"""
from __future__ import annotations

import re

GROUP_COLS = {
    "channel": "channel",
    "status": "status",
    "risk tier": "risk_tier",
    "country": "country",
    "account type": "account_type",
    "flag type": "flag_type",
    "severity": "severity",
    "entity type": "entity_type",
}


def detect_table(q: str) -> str | None:
    if "transaction" in q or "volume" in q or "amount" in q:
        return "transactions"
    if "risk flag" in q or "flag" in q:
        return "risk_flags"
    if "counterpart" in q:
        return "counterparties"
    if "account" in q:
        return "accounts"
    return None


def detect_filters(q: str, table: str) -> list[str]:
    c: list[str] = []

    # value filters that live on a specific table
    if table == "accounts":
        for tier in ("high", "medium", "low"):
            if f"{tier} risk" in q:
                c.append(f"risk_tier = '{tier}'")
                break
        for t in ("institutional", "business", "retail"):
            if t in q:
                c.append(f"account_type = '{t}'")
                break
        m = re.search(r"before (\d{4})", q)
        if m:
            c.append(f"opened_at < '{m.group(1)}-01-01'")

    if table == "transactions":
        for st in ("completed", "pending", "failed"):
            if st in q:
                c.append(f"status = '{st}'")
                break
        for ch in ("wire", "crypto", "card", "ach"):
            if re.search(rf"\b{ch}\b", q):
                c.append(f"channel = '{ch}'")
                break
        m = re.search(r"(?:over|above|greater than)\s+\$?(\d+)", q)
        if m:
            c.append(f"amount_usd > {m.group(1)}")
        m = re.search(r"\bin (20\d{2})\b", q)
        if m:
            y = int(m.group(1))
            c.append(f"txn_date >= '{y}-01-01' AND txn_date < '{y + 1}-01-01'")
        # cross-table keyword: the parser knows the concept, not the schema
        for tier in ("high", "medium", "low"):
            if f"{tier} risk" in q:
                c.append(f"risk_tier = '{tier}'")
                break
        for t in ("institutional", "business", "retail"):
            if t in q:
                c.append(f"account_type = '{t}'")
                break

    if table == "risk_flags":
        for sev in ("high", "medium", "low"):
            if f"{sev} severity" in q:
                c.append(f"severity = '{sev}'")
                break

    if table == "counterparties":
        for et in ("exchange", "bank", "mixer", "merchant"):
            if re.search(rf"\b{et}\b", q):
                c.append(f"entity_type = '{et}'")
                break

    # "mixer counterparty" while the chosen table is transactions
    if table == "transactions" and "mixer" in q:
        c.append("entity_type = 'mixer'")

    return c


def _where(conds: list[str]) -> str:
    return (" WHERE " + " AND ".join(conds)) if conds else ""


def generate(question: str) -> tuple[str | None, str]:
    """Return (sql, intent) or (None, 'no_match')."""
    q = question.lower().strip()
    table = detect_table(q)
    if table is None:
        return None, "no_match"

    conds = detect_filters(q, table)

    # ---- top-N / ranking ------------------------------------------------
    m = re.search(r"top (\d+)", q) or re.search(r"(\d+)\s+most recent", q)
    if m:
        n = int(m.group(1))
        if "most recent" in q:
            return (
                f"SELECT txn_id, txn_date, amount_usd FROM transactions "
                f"ORDER BY txn_date DESC LIMIT {n}",
                "top_n_recent",
            )
        if "largest" in q:
            return (
                f"SELECT txn_id, account_id, amount_usd FROM transactions "
                f"ORDER BY amount_usd DESC LIMIT {n}",
                "top_n_largest",
            )
        # top N <group> by <metric>
        for phrase, col in GROUP_COLS.items():
            if phrase in q:
                agg = "SUM(amount_usd) AS total" if table == "transactions" else "COUNT(*) AS total"
                return (
                    f"SELECT {col}, {agg} FROM {table} "
                    f"GROUP BY {col} ORDER BY total DESC LIMIT {n}",
                    "top_n_group",
                )

    # ---- "which X has the most ..." / "which X is most common" ----------
    if "most" in q and q.startswith("which"):
        for phrase, col in GROUP_COLS.items():
            if phrase in q:
                return (
                    f"SELECT {col}, COUNT(*) AS n FROM {table} "
                    f"GROUP BY {col} ORDER BY n DESC LIMIT 1",
                    "argmax_group",
                )

    # ---- aggregates -----------------------------------------------------
    if "how many" in q:
        agg = "COUNT(*)"
    elif "average" in q or "average transaction" in q:
        agg = "AVG(amount_usd)" if table == "transactions" else "AVG(amount_usd)"
    elif "largest" in q:
        agg = "MAX(amount_usd)"
    elif "smallest" in q:
        agg = "MIN(amount_usd)"
    elif "total" in q or "volume" in q:
        agg = "SUM(amount_usd)" if table == "transactions" else "COUNT(*)"
    else:
        agg = None

    # ---- group by -------------------------------------------------------
    group_col = None
    for phrase, col in GROUP_COLS.items():
        if f"by {phrase}" in q or f"per {phrase}" in q:
            group_col = col
            break

    if group_col:
        a = agg or "COUNT(*)"
        return (
            f"SELECT {group_col}, {a} FROM {table} "
            f"GROUP BY {group_col}",
            "group_by",
        )

    if agg:
        return f"SELECT {agg} FROM {table}{_where(conds)}", "aggregate"

    # ---- list -----------------------------------------------------------
    if q.startswith("list"):
        if table == "accounts":
            return (
                f"SELECT account_id, opened_at FROM accounts{_where(conds)}",
                "list",
            )
        if table == "risk_flags":
            return (
                f"SELECT DISTINCT account_id FROM risk_flags{_where(conds)}",
                "list",
            )
        return f"SELECT * FROM {table}{_where(conds)}", "list"

    return None, "no_match"


def repair(question: str, sql: str, error: str) -> str | None:
    """Conservative repair: drop the WHERE clause of the failed query.

    A column that does not exist on the chosen table is the most common
    template error; retrying without filters turns it into a valid (if often
    imprecise) query. The harness reports repair success separately from
    correctness so this cannot inflate accuracy.
    """
    table = detect_table(question.lower())
    if table is None:
        return None
    agg = "SELECT COUNT(*)"
    return f"{agg} FROM {table}"
