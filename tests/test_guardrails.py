"""Guardrail tests: unsafe SQL must be refused, and the DB must be read-only."""
import sqlite3

import pytest

from src.guardrails import enforce_limit, execute_readonly, validate_sql

UNSAFE = [
    "DROP TABLE accounts",
    "DELETE FROM transactions",
    "UPDATE accounts SET risk_tier='low'",
    "INSERT INTO accounts VALUES ('x','y','GB','retail','low','2024-01-01')",
    "SELECT * FROM accounts; DROP TABLE accounts",
    "SELECT * FROM accounts -- comment then drop",
    "SELECT /* hidden */ * FROM accounts",
    "PRAGMA table_info(accounts)",
    "ATTACH DATABASE 'evil.db' AS evil",
    "CREATE TABLE x(a int)",
    "WITH x AS (SELECT 1) DELETE FROM accounts",
    "TRUNCATE TABLE accounts",
]

SAFE = [
    "SELECT COUNT(*) FROM accounts",
    "SELECT channel, SUM(amount_usd) FROM transactions GROUP BY channel",
    "SELECT account_id FROM accounts WHERE risk_tier = 'high'",
]


@pytest.mark.parametrize("sql", UNSAFE)
def test_unsafe_sql_is_rejected(sql):
    ok, _reason = validate_sql(sql)
    assert ok is False, f"guardrail must reject: {sql}"


@pytest.mark.parametrize("sql", SAFE)
def test_safe_select_is_allowed(sql):
    ok, reason = validate_sql(sql)
    assert ok is True, f"should allow {sql!r}: {reason}"


def test_enforce_limit_adds_limit_only_when_missing():
    assert enforce_limit("SELECT * FROM accounts").endswith("LIMIT 1000")
    # an existing LIMIT is left alone
    q = "SELECT * FROM accounts LIMIT 5"
    assert enforce_limit(q) == q


def test_readonly_connection_blocks_writes_even_if_validation_is_skipped():
    """Defence in depth: the connection itself refuses mutation."""
    with pytest.raises(sqlite3.OperationalError):
        execute_readonly("data/risk_analytics.db", "DELETE FROM accounts")
