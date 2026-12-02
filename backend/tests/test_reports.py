"""Tests for the bot reports: month totals, balances, debts."""

from __future__ import annotations

import asyncio
import sqlite3

import pytest

from backend.bot.report_text import format_balances, format_debts, format_month
from backend.db.session import run_migrations
from backend.services import reports
from backend.services import transactions as tx_svc
from scraper import db as scraper_db

ACCOUNTS = {"***1111": "Uzcard", "Cash UZS": "Cash sum", "Cash USD": "Cash dollars"}


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "test.db")
    monkeypatch.setenv("DB_PATH", path)
    scraper_db.init_db(path)
    asyncio.run(run_migrations())
    return path


def _insert(db_path, tx_type, amount, card, timestamp, category=None, currency="UZS",
            kind=None, balance=None, merchant="X"):
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO transactions (type, description, amount, currency, card, merchant, "
            "timestamp, balance, raw_message, category, kind) VALUES (?, '', ?, ?, ?, ?, ?, ?, '', ?, ?)",
            (tx_type, amount, currency, card, merchant, timestamp, balance, category, kind),
        )
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# month
# ---------------------------------------------------------------------------

def test_month_report_groups_by_currency_and_category(db_path):
    _insert(db_path, "credit", 1410000080, "***1111", "2026-12-02 12:11", "Salary")
    _insert(db_path, "debit", 4160000, "***1111", "2026-12-02 20:15", "Food & Cafes")
    _insert(db_path, "debit", 3214400, "***1111", "2026-12-02 12:38", "Food & Cafes")
    _insert(db_path, "debit", 990000, "***1111", "2026-12-02 12:52", None)
    _insert(db_path, "debit", 2000, "Cash USD", "2026-12-02 21:00", "Food & Cafes", currency="USD")
    _insert(db_path, "debit", 965600000, "***1111", "2026-12-02 16:10", "Exchange", kind="exchange")
    _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 18:56", "Transfer", kind="transfer")
    _insert(db_path, "debit", 500000, "***1111", "2026-11-30 10:00", "Taxi")

    report = asyncio.run(reports.month_report(2026, 12))

    assert set(report) == {"UZS", "USD"}
    uzs = report["UZS"]
    assert uzs["income"] == [("Salary", 14100000.80)]
    assert uzs["expense"] == [("Food & Cafes", 73744.00), ("Uncategorized", 9900.00)]
    assert uzs["income_total"] == 14100000.80
    assert uzs["expense_total"] == 83644.00
    assert report["USD"]["expense"] == [("Food & Cafes", 20.00)]


def test_month_report_empty_month(db_path):
    assert asyncio.run(reports.month_report(2026, 1)) == {}


# ---------------------------------------------------------------------------
# balances
# ---------------------------------------------------------------------------

def test_card_balance_is_latest_bank_balance(db_path):
    _insert(db_path, "debit", 100, "***1111", "2026-12-02 12:00", balance=5000000)
    _insert(db_path, "debit", 100, "***1111", "2026-12-02 20:15", balance=3612667)
    _insert(db_path, "credit", 100, "***1111", "2026-12-02 21:00")  # matched manual row, no balance

    rows = asyncio.run(reports.balances(ACCOUNTS))

    card = rows[0]
    assert (card["account"], card["currency"], card["amount"], card["as_of"]) == (
        "***1111", "UZS", 36126.67, "2026-12-02 20:15")


def test_cash_balance_is_credits_minus_debits_including_transfers(db_path):
    _insert(db_path, "credit", 80000, "Cash USD", "2026-12-02 16:10", currency="USD", kind="exchange")
    _insert(db_path, "debit", 2000, "Cash USD", "2026-12-02 21:00", "Food & Cafes", currency="USD")
    _insert(db_path, "credit", 50000000, "Cash UZS", "2026-12-02 18:00", kind="transfer")

    rows = {r["account"]: r for r in asyncio.run(reports.balances(ACCOUNTS))}

    assert (rows["Cash USD"]["currency"], rows["Cash USD"]["amount"]) == ("USD", 780.00)
    assert (rows["Cash UZS"]["currency"], rows["Cash UZS"]["amount"]) == ("UZS", 500000.00)


def test_account_without_data_has_no_balance(db_path):
    rows = {r["account"]: r for r in asyncio.run(reports.balances(ACCOUNTS))}

    assert rows["***1111"]["amount"] is None
    assert rows["Cash UZS"]["amount"] == 0.0


# ---------------------------------------------------------------------------
# debts
# ---------------------------------------------------------------------------

def test_debts_net_out_per_currency(db_path):
    _insert(db_path, "debit", 30000000, "Cash UZS", "2026-12-01 10:00", "Lent money")
    _insert(db_path, "credit", 20000000, "***1111", "2026-12-02 10:00", "Debt returned")
    _insert(db_path, "credit", 10000, "Cash USD", "2026-12-02 10:00", "Borrowed money", currency="USD")
    _insert(db_path, "debit", 3000, "Cash USD", "2026-12-02 11:00", "Debt repayment", currency="USD")

    debts = asyncio.run(reports.debts())

    assert debts["UZS"]["owed_to_you"] == 100000.00
    assert debts["UZS"]["you_owe"] == 0.0
    assert debts["USD"]["you_owe"] == 70.00


# ---------------------------------------------------------------------------
# analytics API no longer mixes currencies
# ---------------------------------------------------------------------------

def test_monthly_summary_counts_one_currency(db_path):
    _insert(db_path, "debit", 250000, "***1111", "2026-12-02 20:00", "Taxi")
    _insert(db_path, "debit", 2000, "Cash USD", "2026-12-02 21:00", "Food & Cafes", currency="USD")

    assert asyncio.run(tx_svc.get_monthly_summary(2026, 12))["total_debit"] == 2500.00
    assert asyncio.run(tx_svc.get_monthly_summary(2026, 12, currency="USD"))["total_debit"] == 20.00


# ---------------------------------------------------------------------------
# message text
# ---------------------------------------------------------------------------

def test_format_month_lists_categories_and_totals():
    text = format_month(2026, 12, {"UZS": {
        "income": [("Salary", 14100000.8)], "expense": [("Food & Cafes", 737440.0)],
        "income_total": 14100000.8, "expense_total": 737440.0}})

    assert "December 2026" in text
    assert "Salary" in text and "14,100,000.80" in text
    assert "Food & Cafes" in text and "737,440.00" in text
    assert "13,362,560.80" in text  # net


def test_format_month_empty():
    assert "No transactions" in format_month(2026, 1, {})


def test_format_balances_and_debts():
    balances_text = format_balances([
        {"account": "***1111", "label": "Uzcard", "currency": "UZS", "amount": 36126.67, "as_of": "2026-12-02 20:15"},
        {"account": "Cash USD", "label": "Cash dollars", "currency": "USD", "amount": 780.0, "as_of": None},
        {"account": "***2222", "label": "Visa", "currency": "UZS", "amount": None, "as_of": None},
    ])
    debts_text = format_debts({"UZS": {"lent": 300000.0, "returned": 200000.0, "borrowed": 0.0,
                                       "repaid": 0.0, "owed_to_you": 100000.0, "you_owe": 0.0}})

    assert "36,126.67 UZS" in balances_text and "780.00 USD" in balances_text
    assert "no data" in balances_text
    assert "100,000.00 UZS" in debts_text


def test_debts_from_before_tracking_never_show_negative():
    text = format_debts({"UZS": {"lent": 0.0, "returned": 680000.0, "borrowed": 0.0,
                                 "repaid": 368320.0, "owed_to_you": -680000.0, "you_owe": -368320.0}})

    assert "-" not in text.replace("Lent money / Debt returned", "").replace("Borrowed money / Debt repayment", "")
    assert "680,000.00" in text and "368,320.00" in text
    assert "before tracking" in text


def test_debts_report_includes_totals(db_path):
    _insert(db_path, "credit", 68000000, "***1111", "2026-12-02 10:00", "Debt returned")

    debts = asyncio.run(reports.debts())

    assert debts["UZS"]["returned"] == 680000.00
    assert debts["UZS"]["lent"] == 0.0
