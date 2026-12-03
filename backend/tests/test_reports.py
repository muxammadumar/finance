"""Tests for the bot reports: month totals, balances, debts."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import date

import pytest

from backend.bot.report_text import format_balances, format_debts, format_month
from backend.db.session import run_migrations
from backend.services import reports
from backend.tests.html_check import assert_safe_html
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


def test_daily_spending_counts_only_real_uzs_spending_per_day(db_path):
    _insert(db_path, "debit", 4160000, "***1111", "2026-12-02 20:15", "Food & Cafes")
    _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 09:00", "Taxi")
    _insert(db_path, "debit", 250000, "***1111", "2026-12-01 10:00", "Taxi")
    _insert(db_path, "debit", 1000000, "***1111", "2026-12-02 18:56", "Transfer", kind="transfer")
    _insert(db_path, "debit", 2000, "Cash USD", "2026-12-02 21:00", "Food & Cafes", currency="USD")
    _insert(db_path, "debit", 36832000, "***1111", "2026-12-02 11:00", "Debt repayment")

    daily = asyncio.run(reports.daily_spending(2026, 12))

    assert len(daily) == 31
    assert daily[:3] == [2500.0, 51600.0, 0.0]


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
# message text
# ---------------------------------------------------------------------------

def test_format_month():
    text = format_month(2026, 12, {"UZS": {
        "income": [("Salary", 10000000.0), ("Freelance", 200000.5)],
        "expense": [("Groceries", 1500000.0), ("Taxi", 600000.0)],
        "income_total": 10200000.5, "expense_total": 2100000.0}})

    assert text == (
        "<b>December 2026</b>\n"
        "\n"
        "Spent <b>2,100,000 UZS</b> · income 10,200,000.50 · left 8,100,000.50\n"
        "<blockquote expandable>Groceries 1,500,000\n"
        "Taxi 600,000\n"
        "Income: Salary 10,000,000 · Freelance 200,000.50</blockquote>"
    )
    assert_safe_html(text)


def test_format_month_over_and_currencies_kept_apart():
    text = format_month(2026, 12, {
        "UZS": {"income": [("Salary", 100.0)], "expense": [("Taxi", 300.0)],
                "income_total": 100.0, "expense_total": 300.0},
        "USD": {"income": [], "expense": [("Food & Cafes", 20.0)],
                "income_total": 0.0, "expense_total": 20.0},
    })

    assert text == (
        "<b>December 2026</b>\n"
        "\n"
        "Spent <b>300 UZS</b> · income 100 · over by 200\n"
        "<blockquote expandable>Taxi 300\nIncome: Salary 100</blockquote>\n"
        "\n"
        "Spent <b>$20</b>\n"
        "<blockquote expandable>Food &amp; Cafes 20</blockquote>"
    )
    assert_safe_html(text)


def test_format_month_escapes_categories_and_skips_empty_quotes():
    text = format_month(2026, 12, {"UZS": {
        "income": [("A&B <x>", 5.0)], "expense": [],
        "income_total": 5.0, "expense_total": 0.0}})

    assert_safe_html(text)
    assert "<blockquote expandable>Income: A&amp;B &lt;x&gt; 5</blockquote>" in text


def test_format_month_empty():
    assert format_month(2026, 1, {}) == "<b>January 2026</b>: nothing yet"


BALANCE_ROWS = [
    {"account": "***1111", "label": "Uzcard", "currency": "UZS", "amount": 2000000.0, "as_of": "2026-12-02 20:15"},
    {"account": "Cash UZS", "label": "Cash in sum", "currency": "UZS", "amount": 150000.0, "as_of": None},
    {"account": "Cash USD", "label": "Cash in dollars", "currency": "USD", "amount": 800.0, "as_of": None},
    {"account": "***2222", "label": "Visa", "currency": "UZS", "amount": None, "as_of": None},
    {"account": "Cash EUR", "label": "Cash EUR", "currency": "EUR", "amount": 36126.67, "as_of": None},
]


def test_format_balances():
    assert format_balances(BALANCE_ROWS, date(2026, 12, 3)) == (
        "Uzcard ***1111 · 2,000,000 UZS · as of 2 Dec\n"
        "Cash in sum · 150,000 UZS\n"
        "Cash in dollars · $800\n"
        "Visa ***2222 · no data yet\n"
        "Cash EUR · 36,126.67 EUR"
    )


def test_format_debts():
    text = format_debts([
        {"person": "Ali", "currency": "UZS", "amount": 200000.0},
        {"person": "Temur", "currency": "UZS", "amount": 100000.0},
        {"person": "Javohir", "currency": "USD", "amount": -50.0},
    ])

    assert text == "They owe you: Ali 200,000 UZS · Temur 100,000 UZS\nYou owe: Javohir $50"


def test_format_debts_one_side_only():
    assert format_debts([{"person": "Temur", "currency": "UZS", "amount": -50000.0}]) == (
        "You owe: Temur 50,000 UZS")


def test_format_debts_empty():
    assert format_debts([]) == "Nobody owes anything"
