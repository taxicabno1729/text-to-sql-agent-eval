#!/usr/bin/env python3
"""Build the committed SQLite database from schema.sql + deterministic seed data.

    python3 data/seed.py --out data/risk_analytics.db

Everything is driven by random.Random(42) so rebuilding gives the same rows.
"""
from __future__ import annotations

import argparse
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()

COUNTRIES = ["GB", "DE", "SG", "AE", "US", "FR", "NL", "LT", "EE", "ES"]
ACCOUNT_TYPES = ["retail", "business", "institutional"]
RISK_TIERS = ["low", "low", "low", "medium", "medium", "high"]
ENTITY_TYPES = ["exchange", "exchange", "bank", "bank", "mixer", "merchant"]
CHANNELS = ["card", "wire", "crypto", "ach"]
STATUSES = ["completed"] * 8 + ["pending", "failed"]
FLAG_TYPES = ["smurfing", "sanctions_hit", "rapid_cashout", "mule"]
SEVERITIES = ["low", "medium", "high"]
FIRST_NAMES = ["alice", "bob", "carol", "dave", "erin", "farid", "grace", "hugo",
               "iris", "jonas", "karim", "lena", "milo", "nadia", "omar"]
LAST_NAMES = ["ahmed", "brown", "chen", "dubois", "evans", "fischer", "garcia",
              "haddad", "ivanov", "jones", "khan", "lopez", "mueller", "novak"]

START = date(2024, 1, 1)
END = date(2026, 12, 14)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "risk_analytics.db"))
    args = ap.parse_args()

    rng = random.Random(42)
    out = Path(args.out)
    if out.exists():
        out.unlink()

    con = sqlite3.connect(out)
    con.executescript(SCHEMA)

    # 25 accounts
    accounts = []
    for i in range(1, 26):
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        opened = START - timedelta(days=rng.randint(0, 1500))
        accounts.append(
            (
                f"ACC{i:03d}",
                name,
                rng.choice(COUNTRIES),
                rng.choice(ACCOUNT_TYPES),
                rng.choice(RISK_TIERS),
                opened.isoformat(),
            )
        )
    con.executemany(
        "INSERT INTO accounts VALUES (?,?,?,?,?,?)", accounts
    )

    # 15 counterparties
    counterparties = []
    for i in range(1, 16):
        counterparties.append(
            (
                f"CP{i:02d}",
                f"Counterparty {i:02d}",
                rng.choice(COUNTRIES),
                rng.choice(ENTITY_TYPES),
            )
        )
    con.executemany(
        "INSERT INTO counterparties VALUES (?,?,?,?)", counterparties
    )

    # 400 transactions
    span_days = (END - START).days
    txns = []
    for i in range(1, 401):
        acct = rng.choice(accounts)[0]
        cp = rng.choice(counterparties)[0]
        # skewed amounts: many small, a few large
        amount = round(rng.choice([rng.uniform(10, 500), rng.uniform(500, 5000),
                                   rng.uniform(5000, 80000)]), 2)
        day = START + timedelta(days=rng.randint(0, span_days))
        txns.append(
            (
                i,
                acct,
                cp,
                amount,
                day.isoformat(),
                rng.choice(CHANNELS),
                rng.choice(STATUSES),
            )
        )
    con.executemany(
        "INSERT INTO transactions VALUES (?,?,?,?,?,?,?)", txns
    )

    # ~35 risk flags, biased towards high-risk accounts
    high = [a[0] for a in accounts if a[4] == "high"]
    all_ids = [a[0] for a in accounts]
    flags = []
    for i in range(1, 36):
        acct = rng.choice(high) if rng.random() < 0.5 else rng.choice(all_ids)
        day = START + timedelta(days=rng.randint(0, span_days))
        flags.append(
            (i, acct, rng.choice(FLAG_TYPES), rng.choice(SEVERITIES), day.isoformat())
        )
    con.executemany(
        "INSERT INTO risk_flags VALUES (?,?,?,?,?)", flags
    )

    con.commit()
    counts = {
        t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in ("accounts", "counterparties", "transactions", "risk_flags")
    }
    con.close()
    print(f"Wrote {out} -> {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
