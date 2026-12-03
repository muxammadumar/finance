from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

import aiosqlite


# ---------------------------------------------------------------------------
# Path resolution
# ---------------------------------------------------------------------------

# Project root is three levels up from this file:
#   backend/db/session.py  ->  project root
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def get_db_path() -> str:
    """Return the absolute path to the SQLite database.

    Reads from the ``DB_PATH`` environment variable.  If the value is a
    relative path it is resolved against the project root.  Defaults to
    ``finance.db`` in the project root when the variable is not set.
    """
    raw = os.environ.get("DB_PATH", "finance.db")
    path = Path(raw)
    if not path.is_absolute():
        path = _PROJECT_ROOT / path
    return str(path)


# ---------------------------------------------------------------------------
# Row factory
# ---------------------------------------------------------------------------

def _dict_row_factory(cursor: aiosqlite.Cursor, row: tuple) -> dict:
    """Row factory that returns each row as a dict keyed by column name."""
    columns = [col[0] for col in cursor.description]
    return dict(zip(columns, row))


# ---------------------------------------------------------------------------
# Connection factory
# ---------------------------------------------------------------------------

@asynccontextmanager
async def get_db() -> AsyncIterator[aiosqlite.Connection]:
    """Async context manager that yields an aiosqlite connection.

    The connection is configured with:
    - WAL journal mode for concurrent reads
    - Dict row factory for convenient access by column name
    - Foreign key enforcement enabled

    Usage::

        async with get_db() as db:
            cursor = await db.execute("SELECT * FROM transactions LIMIT 10")
            rows = await cursor.fetchall()
            # each row is a dict: {"id": 1, "type": "debit", ...}
    """
    db_path = get_db_path()
    db = await aiosqlite.connect(db_path)
    try:
        db.row_factory = _dict_row_factory
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("PRAGMA foreign_keys=ON")
        yield db
    finally:
        await db.close()


# ---------------------------------------------------------------------------
# Schema migration
# ---------------------------------------------------------------------------

_ADDED_COLUMNS = (
    ("category", "TEXT"),
    ("notes", "TEXT"),
    ("kind", "TEXT"),
    ("linked_tx_id", "INTEGER"),
    # Part of a payment others owe back after a split (backend/services/debts.py).
    ("shared_amount", "INTEGER"),
)

_CREATE_TABLES = (
    # Per-person debt ledger: + they owe the user, - the user owes them (tiyin).
    """CREATE TABLE IF NOT EXISTS debt_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        person TEXT NOT NULL,
        amount INTEGER NOT NULL,
        currency TEXT NOT NULL,
        note TEXT,
        timestamp TEXT NOT NULL,
        transaction_id INTEGER REFERENCES transactions(id),
        created_at TEXT DEFAULT (datetime('now'))
    )""",
    # Which transaction a bot message shows, so replies can refer to it.
    """CREATE TABLE IF NOT EXISTS bot_messages (
        chat_id INTEGER NOT NULL,
        message_id INTEGER NOT NULL,
        transaction_id INTEGER NOT NULL REFERENCES transactions(id),
        PRIMARY KEY (chat_id, message_id)
    )""",
    # Monthly spending limit per category, in UZS tiyin (backend/services/budgets.py).
    """CREATE TABLE IF NOT EXISTS budgets (
        category TEXT PRIMARY KEY,
        amount INTEGER NOT NULL
    )""",
    # Budget alerts already sent, so each level goes out once a month.
    """CREATE TABLE IF NOT EXISTS budget_alerts (
        category TEXT NOT NULL,
        month TEXT NOT NULL,
        level INTEGER NOT NULL,
        PRIMARY KEY (category, month, level)
    )""",
    # Small facts the bot keeps across restarts, e.g. the last weekly summary
    # sent (backend/jobs.py).
    """CREATE TABLE IF NOT EXISTS bot_state (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )""",
)


async def run_migrations() -> None:
    """Apply schema migrations that are safe to re-run.

    Adds columns to the transactions table if they do not already exist:
    ``category`` and ``notes`` (set via the bot), ``kind`` ('transfer' for a
    leg of a move between own cards) and ``linked_tx_id`` (the other leg).
    Each ALTER TABLE is wrapped in a try/except so the function is idempotent.
    """
    async with get_db() as db:
        for column, sql_type in _ADDED_COLUMNS:
            try:
                await db.execute(
                    "ALTER TABLE transactions ADD COLUMN %s %s" % (column, sql_type)
                )
                await db.commit()
            except Exception:
                # Column already exists -- nothing to do.
                pass
        for statement in _CREATE_TABLES:
            await db.execute(statement)
        await db.commit()
