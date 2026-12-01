"""SQLite database layer for Sajawal HostelFlow.

Schema (all amounts are whole Pakistani Rupees, INTEGER):
  members, expense_categories, expenses, expense_shares,
  expense_payments, wallets, wallet_transactions,
  payment_requests, payment_verifications, settings, audit_logs.

Rules enforced here:
  - Foreign keys ON (PRAGMA foreign_keys = ON).
  - Every wallet balance change is recorded as a wallet_transaction
    in the same database transaction (atomic).
  - A payment reference is never auto-verified; verification is a
    separate manual step recorded in payment_verifications.
"""
import os
import shutil
import sqlite3
import time

from . import config

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS members (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    phone       TEXT NOT NULL DEFAULT '',
    active      INTEGER NOT NULL DEFAULT 1,
    notes       TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS expense_categories (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS expenses (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    amount      INTEGER NOT NULL CHECK (amount >= 0),
    category_id INTEGER REFERENCES expense_categories(id),
    date        TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS expense_shares (
    id              TEXT PRIMARY KEY,
    expense_id      TEXT NOT NULL REFERENCES expenses(id) ON DELETE CASCADE,
    member_id       TEXT NOT NULL REFERENCES members(id),
    amount_assigned INTEGER NOT NULL CHECK (amount_assigned >= 0),
    UNIQUE (expense_id, member_id)
);

CREATE TABLE IF NOT EXISTS expense_payments (
    id              TEXT PRIMARY KEY,
    expense_id      TEXT NOT NULL REFERENCES expenses(id) ON DELETE CASCADE,
    member_id       TEXT NOT NULL REFERENCES members(id),
    payer_id        TEXT NOT NULL REFERENCES members(id),
    amount          INTEGER NOT NULL CHECK (amount > 0),
    payment_date    TEXT NOT NULL,
    reference       TEXT NOT NULL DEFAULT '',
    method          TEXT NOT NULL DEFAULT 'cash',
    status          TEXT NOT NULL DEFAULT 'pending',
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wallets (
    id          TEXT PRIMARY KEY,
    owner_type  TEXT NOT NULL CHECK (owner_type IN ('member', 'hostel')),
    owner_id    TEXT NOT NULL,
    balance     INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    UNIQUE (owner_type, owner_id)
);

CREATE TABLE IF NOT EXISTS wallet_transactions (
    id                      TEXT PRIMARY KEY,
    wallet_id               TEXT NOT NULL REFERENCES wallets(id),
    kind                    TEXT NOT NULL,
    amount                  INTEGER NOT NULL CHECK (amount > 0),
    direction               TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    counterparty_wallet_id  TEXT,
    description             TEXT NOT NULL DEFAULT '',
    reference               TEXT NOT NULL DEFAULT '',
    created_at              TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payment_requests (
    id                  TEXT PRIMARY KEY,
    expense_payment_id  TEXT REFERENCES expense_payments(id),
    member_id           TEXT NOT NULL REFERENCES members(id),
    amount              INTEGER NOT NULL CHECK (amount > 0),
    method              TEXT NOT NULL DEFAULT 'cash',
    reference           TEXT NOT NULL DEFAULT '',
    status              TEXT NOT NULL DEFAULT 'pending',
    submitted_at        TEXT NOT NULL,
    verified_at         TEXT,
    verified_by         TEXT NOT NULL DEFAULT '',
    notes               TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS payment_verifications (
    id                  TEXT PRIMARY KEY,
    payment_request_id  TEXT NOT NULL REFERENCES payment_requests(id),
    verified_by         TEXT NOT NULL DEFAULT '',
    decision            TEXT NOT NULL CHECK (decision IN ('verified', 'rejected')),
    note                TEXT NOT NULL DEFAULT '',
    verified_at         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key     TEXT PRIMARY KEY,
    value   TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp   TEXT NOT NULL,
    actor       TEXT NOT NULL DEFAULT '',
    action      TEXT NOT NULL,
    entity_type TEXT NOT NULL DEFAULT '',
    entity_id   TEXT NOT NULL DEFAULT '',
    details     TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_shares_expense ON expense_shares(expense_id);
CREATE INDEX IF NOT EXISTS idx_shares_member ON expense_shares(member_id);
CREATE INDEX IF NOT EXISTS idx_payments_expense ON expense_payments(expense_id);
CREATE INDEX IF NOT EXISTS idx_payments_member ON expense_payments(member_id);
CREATE INDEX IF NOT EXISTS idx_payments_payer ON expense_payments(payer_id);
CREATE INDEX IF NOT EXISTS idx_wtx_wallet ON wallet_transactions(wallet_id);
CREATE INDEX IF NOT EXISTS idx_wtx_ref ON wallet_transactions(reference);
CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(date);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_logs(timestamp);
"""


def connect(db_path=None):
    """Open a SQLite connection with foreign keys enforced."""
    path = db_path or config.DB_PATH
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db(db_path=None):
    """Create schema and seed categories + the common hostel wallet."""
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        for name in config.DEFAULT_CATEGORIES:
            conn.execute(
                "INSERT OR IGNORE INTO expense_categories (name) VALUES (?)",
                (name,),
            )
        # Common hostel wallet (owner_id 'hostel').
        conn.execute(
            "INSERT OR IGNORE INTO wallets (id, owner_type, owner_id, balance, created_at)"
            " VALUES ('wallet_hostel', 'hostel', 'hostel', 0, ?)",
            (now_iso(),),
        )
        conn.commit()
    finally:
        conn.close()


def now_iso():
    """Current local time as ISO string (seconds precision)."""
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())


def today_iso():
    return time.strftime("%Y-%m-%d", time.localtime())


def backup_db(db_path=None, dest_path=None):
    """Copy the database file to a timestamped backup. Returns the path."""
    src = db_path or config.DB_PATH
    if dest_path is None:
        stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime())
        dest_path = os.path.join(
            os.path.dirname(src), "hostelflow_backup_%s.db" % stamp
        )
    shutil.copy2(src, dest_path)
    return dest_path


def restore_db(backup_path, db_path=None):
    """Restore the database from a backup file (overwrites current DB)."""
    dest = db_path or config.DB_PATH
    shutil.copy2(backup_path, dest)
    return dest
