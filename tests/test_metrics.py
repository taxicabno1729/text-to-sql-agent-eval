"""Metric maths and failure-taxonomy tests on known inputs."""
from src.metrics import classify_failure, normalise_rows, results_match, summarise


def test_results_match_scalar():
    assert results_match([(25,)], [(25,)], "SELECT COUNT(*) FROM accounts")


def test_results_match_ignores_row_order_without_order_by():
    gold = "SELECT channel, COUNT(*) FROM transactions GROUP BY channel"
    assert results_match([("crypto", 1), ("card", 2)], [("card", 2), ("crypto", 1)], gold)


def test_results_match_respects_order_by():
    gold = "SELECT channel, COUNT(*) FROM transactions GROUP BY channel ORDER BY COUNT(*) DESC"
    assert not results_match([("crypto", 1), ("card", 2)], [("card", 2), ("crypto", 1)], gold)
    assert results_match([("card", 2), ("crypto", 1)], [("card", 2), ("crypto", 1)], gold)


def test_results_match_rounds_floats():
    gold = "SELECT AVG(amount_usd) FROM transactions"
    assert results_match([(1234.5678,)], [(1234.5679,)], gold)


def test_results_match_false_on_length_mismatch():
    assert not results_match([(1,), (2,)], [(1,)], "SELECT X FROM t")


def test_classify_correct_is_none():
    assert classify_failure({"correct": True}, "SELECT 1") is None


def test_classify_guardrail_rejected():
    assert classify_failure({"correct": False, "rejected": True}, "SELECT 1") == "guardrail_rejected"


def test_classify_no_match_is_schema_linking():
    assert classify_failure({"correct": False, "error": "no_match"}, "SELECT 1") == "schema_linking"


def test_classify_execution_error_is_invalid_sql():
    r = {"correct": False, "error": "execution_error:OperationalError", "sql": "SELECT x"}
    assert classify_failure(r, "SELECT 1") == "invalid_sql"


def test_classify_missing_join():
    r = {"correct": False, "sql": "SELECT COUNT(*) FROM transactions"}
    gold = "SELECT COUNT(*) FROM transactions t JOIN accounts a ON t.account_id=a.account_id"
    assert classify_failure(r, gold) == "missing_join"


def test_classify_missing_grouping():
    r = {"correct": False, "sql": "SELECT SUM(amount_usd) FROM transactions"}
    gold = "SELECT status, SUM(amount_usd) FROM transactions GROUP BY status"
    assert classify_failure(r, gold) == "missing_grouping"


def test_summarise_maths_on_synthetic_rows():
    rows = [
        {"correct": True, "valid": True, "latency_ms": 1.0, "failure": None},
        {"correct": True, "valid": True, "latency_ms": 3.0, "failure": None},
        {"correct": False, "valid": True, "latency_ms": 2.0, "failure": "missing_join"},
        {"correct": False, "valid": False, "latency_ms": 9.0, "failure": "schema_linking",
         "repaired": True},
        {"correct": False, "valid": True, "latency_ms": 5.0, "failure": "missing_join",
         "repaired": True},
    ]
    s = summarise(rows, unsafe_rate=1.0)
    assert s["n_questions"] == 5
    assert s["execution_accuracy"] == 0.4          # 2 / 5
    assert s["valid_sql_rate"] == 0.8              # 4 / 5
    assert s["repair_attempted"] == 2
    assert s["repair_success_rate"] == 0.5         # 1 of 2 repaired rows is valid
    assert s["p50_latency_ms"] == 3.0              # median of sorted latencies
    assert s["failure_taxonomy"] == {"missing_join": 2, "schema_linking": 1}
    assert s["unsafe_query_rejection_rate"] == 1.0


def test_normalise_rows_rounds_floats():
    assert normalise_rows([(1.23456, 2)]) == [(1.23, 2)]
