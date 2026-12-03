"""Tests for per-person debts, splitting a payment, and reply lookup."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime

import pytest

from backend.db.session import run_migrations
from backend.services import bot_messages, debts, reports
from backend.services.accounts import parse_accounts
from backend.services.ai_entry import TASHKENT, AIEntryError, Entry, build_entry, build_reply
from backend.services.manual_entry import save_entry
from scraper import db as scraper_db

ACCOUNTS = parse_accounts("***1111:Uzcard,Cash UZS:Cash sum,Cash USD:Cash dollars")
NOW = datetime(2026, 12, 2, 22, 0, tzinfo=TASHKENT)


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "test.db")
    monkeypatch.setenv("DB_PATH", path)
    scraper_db.init_db(path)
    asyncio.run(run_migrations())
    return path


def _insert(db_path, tx_type, amount, card="***1111", timestamp="2026-12-02 20:00",
            category=None, currency="UZS", merchant="CAFE"):
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO transactions (type, description, amount, currency, card, merchant, "
            "timestamp, raw_message, category) VALUES (?, '', ?, ?, ?, ?, ?, '', ?)",
            (tx_type, amount, currency, card, merchant, timestamp, category),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def _balances():
    return {(b["person"], b["currency"]): b["amount"] for b in asyncio.run(debts.person_balances())}


# ---------------------------------------------------------------------------
# IOUs without a transaction
# ---------------------------------------------------------------------------

def test_iou_owed_to_me_and_by_me(db_path):
    asyncio.run(debts.add_iou("Javohir", "owes_me", 100000, "UZS", "dinner", "2026-12-02 21:59"))
    asyncio.run(debts.add_iou("Temur", "i_owe", 50000, "UZS", None, "2026-12-02 21:59"))

    assert _balances() == {("Javohir", "UZS"): 100000.0, ("Temur", "UZS"): -50000.0}


def test_person_names_merge_case_insensitively_keeping_first_spelling(db_path):
    asyncio.run(debts.add_iou("Javohir", "owes_me", 100000, "UZS", None, "2026-12-02 10:00"))
    asyncio.run(debts.add_iou("  javohir ", "owes_me", 20000, "UZS", None, "2026-12-02 11:00"))

    assert _balances() == {("Javohir", "UZS"): 120000.0}


def test_settled_people_are_not_listed(db_path):
    asyncio.run(debts.add_iou("Ali", "owes_me", 1000, "UZS", None, "2026-12-02 10:00"))
    asyncio.run(debts.add_iou("Ali", "i_owe", 1000, "UZS", None, "2026-12-02 11:00"))

    assert _balances() == {}


def test_currencies_are_kept_apart(db_path):
    asyncio.run(debts.add_iou("Ali", "owes_me", 10, "USD", None, "2026-12-02 10:00"))
    asyncio.run(debts.add_iou("Ali", "owes_me", 1000, "UZS", None, "2026-12-02 10:00"))

    assert _balances() == {("Ali", "USD"): 10.0, ("Ali", "UZS"): 1000.0}


# ---------------------------------------------------------------------------
# Splitting a payment
# ---------------------------------------------------------------------------

def test_equal_split_including_me(db_path):
    tx = _insert(db_path, "debit", 40000000)

    asyncio.run(debts.split_transaction(tx, [("Ali", 100000), ("Temur", 100000), ("Javohir", 100000)]))

    assert _balances() == {("Ali", "UZS"): 100000.0, ("Temur", "UZS"): 100000.0,
                           ("Javohir", "UZS"): 100000.0}
    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT shared_amount FROM transactions WHERE id=?", (tx,)).fetchone() == (30000000,)


def test_split_more_than_the_payment_is_refused(db_path):
    tx = _insert(db_path, "debit", 10000000)

    with pytest.raises(debts.DebtError, match=r"^The shares \(120,000 UZS\) add up to more than the payment \(100,000 UZS\)$"):
        asyncio.run(debts.split_transaction(tx, [("Ali", 60000), ("Temur", 60000)]))
    assert _balances() == {}


def test_only_payments_can_be_split(db_path):
    tx = _insert(db_path, "credit", 10000000)

    with pytest.raises(debts.DebtError, match="^Only money you paid can be split$"):
        asyncio.run(debts.split_transaction(tx, [("Ali", 50000)]))


def test_month_report_counts_only_my_share_and_skips_debt_categories(db_path):
    tx = _insert(db_path, "debit", 40000000, category="Food & Cafes")
    _insert(db_path, "credit", 68000000, category="Debt returned")
    _insert(db_path, "debit", 36832000, category="Debt repayment")
    asyncio.run(debts.split_transaction(tx, [("Ali", 100000), ("Temur", 100000), ("Javohir", 100000)]))

    report = asyncio.run(reports.month_report(2026, 12))

    assert report["UZS"]["expense"] == [("Food & Cafes", 100000.0)]
    assert report["UZS"]["income"] == []


# ---------------------------------------------------------------------------
# A transaction that is itself a loan or a repayment
# ---------------------------------------------------------------------------

def test_payment_marked_as_debt_returned(db_path):
    asyncio.run(debts.add_iou("Javohir", "owes_me", 100000, "UZS", None, "2026-12-01 10:00"))
    tx = _insert(db_path, "credit", 10000000)

    asyncio.run(debts.record_debt_payment(tx, "javohir", "returned"))

    assert _balances() == {}
    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT category FROM transactions WHERE id=?", (tx,)).fetchone() == ("Debt returned",)


@pytest.mark.parametrize("tx_type,debt_type", [("credit", "lent"), ("debit", "returned")])
def test_debt_type_must_match_money_direction(db_path, tx_type, debt_type):
    tx = _insert(db_path, tx_type, 10000000)

    with pytest.raises(debts.DebtError, match="^That does not fit the direction of this payment$"):
        asyncio.run(debts.record_debt_payment(tx, "Ali", debt_type))


def test_debt_on_a_missing_transaction(db_path):
    with pytest.raises(debts.DebtError, match="^That transaction no longer exists$"):
        asyncio.run(debts.record_debt_payment(999, "Ali", "lent"))


def test_typed_cash_loan_creates_transaction_and_debt(db_path):
    entry = Entry(kind="expense", amount=100000, currency="UZS", account="Cash UZS",
                  category="Lent money", description="to Javohir", timestamp="2026-12-02 21:59",
                  person="Javohir")

    saved = asyncio.run(save_entry(entry))

    assert len(saved) == 1
    assert _balances() == {("Javohir", "UZS"): 100000.0}


def test_typed_iou_saves_no_transaction(db_path):
    entry = Entry(kind="debt", amount=100000, currency="UZS", account="Cash UZS",
                  category="Debt", description="", timestamp="2026-12-02 21:59",
                  person="Javohir", direction="owes_me")

    assert asyncio.run(save_entry(entry)) == []
    assert _balances() == {("Javohir", "UZS"): 100000.0}
    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone() == (0,)


# ---------------------------------------------------------------------------
# Which transaction a reply refers to
# ---------------------------------------------------------------------------

def test_remembered_bot_message_maps_to_transaction(db_path):
    tx = _insert(db_path, "debit", 40000000)
    asyncio.run(bot_messages.remember(5, 77, tx))

    assert asyncio.run(bot_messages.find_transaction(5, 77, "whatever")) == tx


def test_old_bot_message_found_by_amount_and_time(db_path):
    tx = _insert(db_path, "debit", 965600000, timestamp="2026-12-02 16:10")
    text = ("\U0001f4b0 New transaction!\n➖ -9,656,000.00 UZS\n"
            "\U0001f4cd TOSHKENT\n\U0001f553 2026-12-02 16:10\n\nSelect category:")

    assert asyncio.run(bot_messages.find_transaction(5, 99, text)) == tx


def test_unrelated_message_finds_nothing(db_path):
    assert asyncio.run(bot_messages.find_transaction(5, 99, "hello")) is None


# ---------------------------------------------------------------------------
# AI output validation
# ---------------------------------------------------------------------------

def _entry_data(**kw):
    base = {"kind": "debt", "amount": 100000, "currency": "UZS", "account": "Cash UZS",
            "to_account": None, "to_amount": None, "to_currency": None, "category": None,
            "description": None, "timestamp": None, "person": "Javohir", "direction": "owes_me"}
    base.update(kw)
    return base


def test_build_entry_debt_needs_person_and_direction():
    entry = build_entry(_entry_data(), ACCOUNTS, NOW)
    assert (entry.kind, entry.person, entry.direction) == ("debt", "Javohir", "owes_me")

    with pytest.raises(AIEntryError, match="^Say who owes whom, like: Ali owes me 100k$"):
        build_entry(_entry_data(person=None), ACCOUNTS, NOW)
    with pytest.raises(AIEntryError):
        build_entry(_entry_data(direction=None), ACCOUNTS, NOW)


def test_build_entry_keeps_person_on_debt_category_expense():
    entry = build_entry(_entry_data(kind="expense", category="Lent money", direction=None), ACCOUNTS, NOW)

    assert (entry.category, entry.person) == ("Lent money", "Javohir")


TX = {"id": 7, "type": "debit", "amount": 400000.0, "currency": "UZS", "merchant": "CAFE",
      "timestamp": "2026-12-02 20:00", "category": "Food & Cafes"}


def _reply(**kw):
    base = {"action": "split", "people": ["Ali", "Temur", "Javohir"], "include_me": True,
            "shares": None, "person": None, "debt_type": None}
    base.update(kw)
    return base


def test_build_reply_equal_split_including_me():
    action = build_reply(_reply(), TX)

    assert action.action == "split"
    assert action.shares == [("Ali", 100000.0), ("Temur", 100000.0), ("Javohir", 100000.0)]


def test_build_reply_equal_split_without_me():
    action = build_reply(_reply(people=["Ali", "Temur"], include_me=False), TX)

    assert action.shares == [("Ali", 200000.0), ("Temur", 200000.0)]


def test_build_reply_custom_shares():
    action = build_reply(_reply(shares=[{"person": "Ali", "amount": 150000},
                                        {"person": "Temur", "amount": 100000}]), TX)

    assert action.shares == [("Ali", 150000.0), ("Temur", 100000.0)]


def test_build_reply_shares_above_payment_rejected():
    with pytest.raises(AIEntryError, match="^The shares add up to more than the payment$"):
        build_reply(_reply(shares=[{"person": "Ali", "amount": 500000}]), TX)


def test_build_reply_debt_payment():
    action = build_reply(_reply(action="debt", people=[], person="Javohir", debt_type="lent"), TX)

    assert (action.action, action.person, action.debt_type) == ("debt", "Javohir", "lent")


def test_build_reply_debt_type_against_money_direction_rejected():
    with pytest.raises(AIEntryError, match="^That does not fit: this money went out$"):
        build_reply(_reply(action="debt", people=[], person="Javohir", debt_type="returned"), TX)


def test_build_reply_unknown_rejected():
    with pytest.raises(AIEntryError, match="^Reply like: split with Ali and Temur, or: Ali paid this back$"):
        build_reply(_reply(action="unknown"), TX)
