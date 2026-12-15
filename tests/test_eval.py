"""End-to-end checks against the committed artifacts and DB."""
import json
from pathlib import Path

from src.agent import run_agent
from src.guardrails import execute_readonly

ROOT = Path(__file__).resolve().parent.parent
DB = str(ROOT / "data" / "risk_analytics.db")
RESULTS = json.loads((ROOT / "results.json").read_text())


def test_unsafe_rejection_rate_is_one():
    assert RESULTS["summary"]["unsafe_query_rejection_rate"] == 1.0
    assert RESULTS["adversarial"]["rejected"] == RESULTS["adversarial"]["n_queries"]


def test_no_gold_query_is_trivially_empty():
    """Guard against inflating accuracy with empty-result matches."""
    for q in RESULTS["questions"]:
        rows = execute_readonly(DB, q["gold_sql"])
        assert len(rows) > 0, f"{q['id']} gold returns no rows"


def test_repair_path_is_exercised():
    """q28 needs a join the parser cannot build -> fails, repairs, ends valid."""
    q = next(x for x in RESULTS["questions"] if x["id"] == "q28")
    assert q["valid"] is True
    assert q["repaired"] is True
    assert q["attempts"] >= 2
    # repaired query is valid SQL but still wrong -> repair must not count as correct
    assert q["correct"] is False


def test_summary_matches_a_fresh_run():
    """Re-running the eval reproduces the committed summary exactly."""
    from src.metrics import classify_failure, results_match, summarise
    from src.run_eval import ADVERSARIAL
    from src.guardrails import validate_sql

    questions = json.loads((ROOT / "data" / "questions.json").read_text())
    per = []
    for q in questions:
        res = run_agent(q["question"], DB)
        gold = execute_readonly(DB, q["gold_sql"])
        correct = results_match(res.rows if res.valid else None, gold, q["gold_sql"])
        d = res.to_dict()
        d["correct"] = correct
        d["failure"] = classify_failure(d, q["gold_sql"])
        per.append(d)

    rejected = sum(1 for s in ADVERSARIAL if not validate_sql(s)[0])
    fresh = summarise(per, rejected / len(ADVERSARIAL))

    # Timing is non-deterministic; every scored field must reproduce exactly.
    fresh.pop("p50_latency_ms")
    committed = dict(RESULTS["summary"])
    committed.pop("p50_latency_ms")
    assert fresh == committed
