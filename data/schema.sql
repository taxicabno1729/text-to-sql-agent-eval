-- Risk analytics schema (SQLite). Small enough to commit, realistic enough to
-- exercise joins, aggregations, filters and date ranges in text-to-SQL.

CREATE TABLE accounts (
    account_id    TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    country       TEXT NOT NULL,
    account_type  TEXT NOT NULL,      -- retail | business | institutional
    risk_tier     TEXT NOT NULL,      -- low | medium | high
    opened_at     TEXT NOT NULL       -- YYYY-MM-DD
);

CREATE TABLE counterparties (
    counterparty_id TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    country         TEXT NOT NULL,
    entity_type     TEXT NOT NULL     -- exchange | bank | mixer | merchant
);

CREATE TABLE transactions (
    txn_id          INTEGER PRIMARY KEY,
    account_id      TEXT NOT NULL REFERENCES accounts(account_id),
    counterparty_id TEXT NOT NULL REFERENCES counterparties(counterparty_id),
    amount_usd      REAL NOT NULL,
    txn_date        TEXT NOT NULL,    -- YYYY-MM-DD
    channel         TEXT NOT NULL,    -- card | wire | crypto | ach
    status          TEXT NOT NULL     -- completed | pending | failed
);

CREATE TABLE risk_flags (
    flag_id    INTEGER PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(account_id),
    flag_type  TEXT NOT NULL,         -- smurfing | sanctions_hit | rapid_cashout | mule
    severity   TEXT NOT NULL,         -- low | medium | high
    flagged_at TEXT NOT NULL
);

CREATE INDEX idx_txn_account ON transactions(account_id);
CREATE INDEX idx_txn_date ON transactions(txn_date);
CREATE INDEX idx_flag_account ON risk_flags(account_id);
