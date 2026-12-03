"""Tests for linking own card-to-card transfers (debit leg + credit leg)."""

from __future__ import annotations

import asyncio
import sqlite3

import pytest

from backend.db.session import run_migrations
from backend.services import reports, stats
from backend.services.transfers import link_all_transfers, link_transfer
from scraper import db as scraper_db


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "test.db")
    monkeypatch.setenv("DB_PATH", path)
    scraper_db.init_db(path)
    asyncio.run(run_migrations())
    return path


def _insert(db_path, tx_type, amount, card, timestamp, merchant="X", currency="UZS"):
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO transactions (type, description, amount, currency, card, "
            "merchant, timestamp, raw_message) VALUES (?, '', ?, ?, ?, ?, ?, '')",
            (tx_type, amount, currency, card, merchant, timestamp),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def _row(db_path, tx_id):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(
            "SELECT kind, linked_tx_id, category FROM transactions WHERE id = ?", (tx_id,)
        ).fetchone()
    finally:
        conn.close()


def test_debit_and_credit_on_different_cards_are_linked(db_path):
    debit = _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 18:56")
    credit = _insert(db_path, "credit", 1000000, "***2222", "2026-12-02 19:00")

    pair = asyncio.run(link_transfer(credit))

    assert pair["id"] == debit
    assert _row(db_path, debit) == ("transfer", credit, "Transfer")
    assert _row(db_path, credit) == ("transfer", debit, "Transfer")


def test_different_amount_is_not_a_transfer(db_path):
    _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 18:56")
    credit = _insert(db_path, "credit", 999900, "***2222", "2026-12-02 18:57")

    assert asyncio.run(link_transfer(credit)) is None
    assert _row(db_path, credit) == (None, None, None)


def test_same_card_is_not_a_transfer(db_path):
    _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 18:56")
    credit = _insert(db_path, "credit", 1000000, "***1111", "2026-12-02 18:57")

    assert asyncio.run(link_transfer(credit)) is None


def test_different_currency_is_not_a_transfer(db_path):
    _insert(db_path, "debit", 1000, "***1111", "2026-12-02 18:56", currency="USD")
    credit = _insert(db_path, "credit", 1000, "***2222", "2026-12-02 18:57")

    assert asyncio.run(link_transfer(credit)) is None


def test_outside_time_window_is_not_a_transfer(db_path):
    _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 18:40")
    credit = _insert(db_path, "credit", 1000000, "***2222", "2026-12-02 19:00")

    assert asyncio.run(link_transfer(credit)) is None


def test_closest_unlinked_candidate_wins(db_path):
    far = _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 18:52")
    near = _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 18:59")
    credit = _insert(db_path, "credit", 1000000, "***2222", "2026-12-02 19:00")

    pair = asyncio.run(link_transfer(credit))

    assert pair["id"] == near
    assert _row(db_path, far) == (None, None, None)


def test_already_linked_leg_is_not_reused(db_path):
    debit = _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 18:56")
    first = _insert(db_path, "credit", 1000000, "***2222", "2026-12-02 18:57")
    second = _insert(db_path, "credit", 1000000, "***3333", "2026-12-02 18:58")
    asyncio.run(link_transfer(first))

    assert asyncio.run(link_transfer(second)) is None
    assert _row(db_path, debit)[1] == first


def test_existing_category_is_kept(db_path):
    debit = _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 18:56")
    credit = _insert(db_path, "credit", 1000000, "***2222", "2026-12-02 18:57")
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE transactions SET category = 'Savings' WHERE id = ?", (debit,))
    conn.commit()
    conn.close()

    asyncio.run(link_transfer(credit))

    assert _row(db_path, debit) == ("transfer", credit, "Savings")


@pytest.mark.parametrize("cash_side", ["debit", "credit"])
def test_cash_rows_are_never_auto_linked(db_path, cash_side):
    card_side = "credit" if cash_side == "debit" else "debit"
    cash = _insert(db_path, cash_side, 1000000, "Cash UZS", "2026-12-02 18:56")
    card = _insert(db_path, card_side, 1000000, "***2222", "2026-12-02 18:57")

    assert asyncio.run(link_transfer(card)) is None
    assert asyncio.run(link_transfer(cash)) is None


def test_link_all_transfers_is_idempotent(db_path):
    _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 18:56")
    _insert(db_path, "credit", 1000000, "***2222", "2026-12-02 18:57")
    _insert(db_path, "debit", 500000, "***1111", "2026-12-02 20:00")

    assert asyncio.run(link_all_transfers()) == 1
    assert asyncio.run(link_all_transfers()) == 0


def test_month_report_excludes_transfers(db_path):
    _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 18:56")
    credit = _insert(db_path, "credit", 1000000, "***2222", "2026-12-02 18:57")
    _insert(db_path, "debit", 250000, "***1111", "2026-12-02 20:00")
    asyncio.run(link_transfer(credit))

    report = asyncio.run(reports.month_report(2026, 12))

    assert report["UZS"]["expense_total"] == 2500.00
    assert report["UZS"]["income_total"] == 0.0
    assert report["UZS"]["income"] == []


def test_reports_exclude_currency_exchange(db_path):
    sold = _insert(db_path, "debit", 965600000, "***1111", "2026-12-02 16:10", merchant="BANK")
    bought = _insert(db_path, "credit", 80000, "Cash USD", "2026-12-02 16:10", currency="USD")
    _insert(db_path, "debit", 250000, "***1111", "2026-12-02 20:00", merchant="SHOP")
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE transactions SET kind = 'exchange' WHERE id IN (?, ?)", (sold, bought))
    conn.commit()
    conn.close()

    report = asyncio.run(reports.month_report(2026, 12))
    merchants = asyncio.run(stats.top_merchants(2026, 12))

    assert set(report) == {"UZS"}
    assert report["UZS"]["expense_total"] == 2500.00
    assert report["UZS"]["income_total"] == 0.0
    assert merchants == [{"merchant": "SHOP", "total": 2500.00, "count": 1}]


def test_top_merchants_and_daily_spending_exclude_transfers(db_path):
    _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 18:56", merchant="UZCARD TO VISA")
    credit = _insert(db_path, "credit", 1000000, "***2222", "2026-12-02 18:57")
    _insert(db_path, "debit", 250000, "***1111", "2026-12-02 20:00", merchant="SHOP")
    asyncio.run(link_transfer(credit))

    merchants = asyncio.run(stats.top_merchants(2026, 12))
    daily = asyncio.run(reports.daily_spending(2026, 12))

    assert merchants == [{"merchant": "SHOP", "total": 2500.00, "count": 1}]
    assert daily[:3] == [0.0, 2500.00, 0.0]
    assert sum(daily) == 2500.00
