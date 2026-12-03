"""Tests for saving AI-parsed entries without double-counting bank data."""

from __future__ import annotations

import asyncio
import sqlite3

import pytest

from backend.db.session import run_migrations
from backend.services.ai_entry import Entry
from backend.services.manual_entry import EntrySaveError, save_entry
from scraper import db as scraper_db


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "test.db")
    monkeypatch.setenv("DB_PATH", path)
    scraper_db.init_db(path)
    asyncio.run(run_migrations())
    return path


def _insert(db_path, tx_type, amount, card, timestamp, currency="UZS"):
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO transactions (type, description, amount, currency, card, merchant, "
            "timestamp, raw_message) VALUES (?, '', ?, ?, ?, 'BANK', ?, '')",
            (tx_type, amount, currency, card, timestamp),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def _rows(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(
            "SELECT id, type, amount, currency, card, category, kind, linked_tx_id, merchant "
            "FROM transactions ORDER BY id"
        ).fetchall()
    finally:
        conn.close()


def _entry(**kw):
    base = dict(kind="expense", amount=20.0, currency="USD", account="Cash USD",
                to_account=None, to_amount=None, to_currency=None,
                category="Food & Cafes", description="dinner", timestamp="2026-12-02 21:00")
    base.update(kw)
    return Entry(**base)


def test_cash_expense_is_inserted_as_debit(db_path):
    saved = asyncio.run(save_entry(_entry()))

    assert [t["id"] for t in saved] == [1]
    assert _rows(db_path) == [(1, "debit", 2000, "USD", "Cash USD", "Food & Cafes", None, None, "dinner")]


def test_cash_income_is_inserted_as_credit(db_path):
    asyncio.run(save_entry(_entry(kind="income", amount=500000, currency="UZS",
                                  account="Cash UZS", category="Debt returned")))

    assert _rows(db_path)[0][1:6] == ("credit", 50000000, "UZS", "Cash UZS", "Debt returned")


def test_card_expense_categorizes_the_existing_bank_transaction(db_path):
    bank = _insert(db_path, "debit", 5000000, "***1111", "2026-12-02 20:40")

    saved = asyncio.run(save_entry(_entry(amount=50000, currency="UZS", account="***1111",
                                          category="Taxi", description="taxi home")))

    assert [t["id"] for t in saved] == [bank]
    assert len(_rows(db_path)) == 1
    assert _rows(db_path)[0][5] == "Taxi"


def test_card_expense_without_bank_transaction_is_refused(db_path):
    message = r"^The bank has not reported 50,000 UZS on \*\*\*1111 yet. Send this again once it has$"
    with pytest.raises(EntrySaveError, match=message):
        asyncio.run(save_entry(_entry(amount=50000, currency="UZS", account="***1111")))

    assert _rows(db_path) == []


def test_bank_transaction_outside_a_day_is_not_matched(db_path):
    _insert(db_path, "debit", 5000000, "***1111", "2026-11-30 20:40")

    with pytest.raises(EntrySaveError):
        asyncio.run(save_entry(_entry(amount=50000, currency="UZS", account="***1111")))


def test_card_withdrawal_to_cash_links_bank_debit_and_inserts_cash_credit(db_path):
    bank = _insert(db_path, "debit", 50000000, "***1111", "2026-12-02 18:00")

    saved = asyncio.run(save_entry(_entry(kind="transfer", amount=500000, currency="UZS",
                                          account="***1111", to_account="Cash UZS",
                                          to_amount=500000, to_currency="UZS", category="Transfer")))

    cash = [t for t in saved if t["card"] == "Cash UZS"][0]
    rows = {r[0]: r for r in _rows(db_path)}
    assert rows[bank][6:8] == ("transfer", cash["id"])
    assert rows[cash["id"]][1:8] == ("credit", 50000000, "UZS", "Cash UZS", "Transfer", "transfer", bank)


def test_cash_exchange_inserts_both_legs_linked(db_path):
    asyncio.run(save_entry(_entry(kind="exchange", amount=100, currency="USD", account="Cash USD",
                                  to_account="Cash UZS", to_amount=1207000, to_currency="UZS",
                                  category="Exchange")))

    rows = _rows(db_path)
    assert [(r[1], r[2], r[3], r[4], r[6], r[7]) for r in rows] == [
        ("debit", 10000, "USD", "Cash USD", "exchange", 2),
        ("credit", 120700000, "UZS", "Cash UZS", "exchange", 1),
    ]


def test_already_linked_bank_transaction_is_not_reused(db_path):
    bank = _insert(db_path, "debit", 50000000, "***1111", "2026-12-02 18:00")
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE transactions SET kind='transfer', linked_tx_id=99 WHERE id=?", (bank,))
    conn.commit()
    conn.close()

    with pytest.raises(EntrySaveError):
        asyncio.run(save_entry(_entry(kind="transfer", amount=500000, currency="UZS",
                                      account="***1111", to_account="Cash UZS",
                                      to_amount=500000, to_currency="UZS", category="Transfer")))
