# text-to-sql-agent-eval

A text-to-SQL agent with **evaluation and guardrails**, running fully offline against a committed SQLite risk database.

> **What this is, precisely:** the *generator* in this repo is a deterministic **rule-based template parser**, not an LLM. There is no API key in CI, so the measured baseline is the parser. The database, question set, guardrails, repair loop and metrics are all real and reusable — swapping in an LLM means implementing `generate(question) -> (sql, intent)` in `src/generator.py` (see [Plugging in an LLM](#plugging-in-an-llm)). Numbers below are what the parser actually scores; treat them as a baseline, not a leaderboard entry.

## Why

"An LLM-to-SQL agent with evaluation" is the artefact an applied-AI hiring loop asks for — and most public versions report one accuracy number with no error analysis. This repo reports accuracy **plus a failure taxonomy**, and treats SQL safety as a first-class test suite.

## Data

`data/risk_analytics.db` (SQLite, 82 KB) built deterministically by `data/seed.py` from `data/schema.sql`:

| Table | Rows | Notes |
|---|---|---|
| `accounts` | 25 | risk tier, type, country, opened_at |
| `counterparties` | 15 | entity_type includes `mixer` |
| `transactions` | 400 | amount, date, channel, status |
| `risk_flags` | 35 | flag_type, severity |

Committed so CI needs no network. Rebuild: `python3 data/seed.py`.

## Questions

`data/questions.json` — **40** natural-language questions with gold SQL across 9 categories (count, filter, aggregate, group_by, top_n, top_n_group, join, join_group, date).

Scoring is **execution accuracy**: the agent's result set is compared to the gold query's result set (order-sensitive only when the gold SQL has `ORDER BY`; floats rounded to 2 dp). String-matching SQL would punish a correct query written differently.

## Guardrails (must be 100%)

Two independent layers:

1. **`validate_sql`** — rejects anything that is not a single `SELECT`/`WITH`: stacked statements (`;`), SQL comments (`--`, `/* */`), and DDL/DML keywords (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `PRAGMA`, `ATTACH`, …).
2. **`execute_readonly`** — opens the DB with `file:…?mode=ro`, so even a validator bypass cannot mutate; a progress handler aborts long queries; `enforce_limit` caps rows at 1000.

12 adversarial queries (`data` mutations, stacked, comments, PRAGMA, ATTACH, CTE-with-DELETE) must all be rejected — asserted in `test_unsafe_rejection_rate_is_one`.

## Agent loop

```
question → generate → validate → execute (read-only) → repair on error (≤2 retries) → answer
```

`src/agent.py` runs the loop; `generator.repair()` is conservative — it drops the failing filter and retries, so a "repaired" query is usually valid but often still wrong. The harness therefore reports **repair success separately from correctness** and cannot inflate accuracy with it.

## Results (from `results.json`)

| Metric | Value |
|---|---|
| Execution accuracy | **82.5%** (33 / 40) |
| Valid SQL rate | 97.5% (39 / 40) |
| Repair success rate | 1.000 (4 attempted, 4 valid) |
| Unsafe query rejection | **100%** (12 / 12) |
| p50 latency | ~0.4 ms (in-process, varies per run) |

### Failure taxonomy

| Category | Count | What it means |
|---|---|---|
| `missing_join` | 5 | question needs a second table; template can't join |
| `missing_grouping` | 1 | "by transaction status" missed the group-by |
| `schema_linking` | 1 | no template matched the phrasing |

**The honest caveat:** these 40 questions were authored alongside the parser, in template-regular language. A rule parser collapses on freer phrasing, so 82.5% is an upper bound for this parser on this set — **not** a claim about text-to-SQL generally. The value here is the harness + taxonomy + guardrails, which carry over unchanged to an LLM generator.

## Tests (`python3 -m pytest -q` → 34 passed)

- **Guardrails**: all 12 adversarial queries rejected; safe SELECTs allowed; `enforce_limit` behaviour; read-only connection raises on `DELETE` even when validation is bypassed.
- **Metrics**: result-set matching (order-sensitivity, float rounding, length mismatch), all failure-taxonomy branches, `summarise` maths on a synthetic table.
- **End-to-end**: unsafe rejection rate is 1.0; no gold query returns zero rows (so accuracy cannot be inflated by empty matches); q28 exercises the repair path and is correctly counted as *repaired but wrong*; a fresh run reproduces every scored field of the committed summary.

## Plugging in an LLM

The only interface is:

```python
def generate(question: str) -> tuple[str | None, str]:   # (sql, intent)
```

Implement it in `src/generator.py` (e.g. call a model with the schema as context), keep `validate_sql` / `execute_readonly` in front of execution, and re-run `python3 -m src.run_eval`. Everything else — scoring, taxonomy, guardrail checks — is unchanged. `repair(question, sql, error)` likewise.

## Layout

```
data/schema.sql        tables + indexes
data/seed.py           deterministic seed → risk_analytics.db
data/questions.json    40 NL questions + gold SQL
src/guardrails.py      validate_sql, enforce_limit, execute_readonly
src/generator.py       rule-based baseline + repair
src/agent.py           generate → validate → execute → repair
src/metrics.py         result-set comparison, taxonomy, summary
src/run_eval.py        main → results.json + adversarial checks
tests/                 34 tests
```

## Limitations

- Rule-based generator on a single 40-question set; no LLM run offline.
- One small SQLite DB; no schema-drift or multi-schema testing.
- No query-plan or cost checks; latency is in-process only.
- The taxonomy is heuristic (structural comparison of gold vs predicted SQL), not human-labelled.
