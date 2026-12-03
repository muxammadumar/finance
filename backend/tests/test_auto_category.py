"""Tests for filing a new transaction automatically by the merchant's history."""

from __future__ import annotations

import asyncio
import sqlite3
from types import SimpleNamespace

import pytest

from backend.api import internal
from backend.bot import handlers
from backend.bot.notifications import (
    EXPENSE_CATEGORIES,
    change_category_keyboard,
    send_transaction_notification,
)
from backend.db.session import run_migrations
from backend.services import bot_messages
from backend.services import transactions as tx_svc
from backend.services.auto_category import apply_usual_category, usual_category
from scraper import db as scraper_db

TELEGRAM_CALLBACK_DATA_LIMIT = 64  # bytes


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "test.db")
    monkeypatch.setenv("DB_PATH", path)
    scraper_db.init_db(path)
    asyncio.run(run_migrations())
    return path


def _insert(db_path, timestamp, category=None, merchant="CAFE", tx_type="debit",
            card="***1111", kind=None, notes=None, amount=250000):
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO transactions (type, description, amount, currency, card, merchant, "
            "timestamp, raw_message, category, kind, notes) VALUES (?, '', ?, 'UZS', ?, ?, ?, '', ?, ?, ?)",
            (tx_type, amount, card, merchant, timestamp, category, kind, notes),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def _category(db_path, tx_id):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(
            "SELECT category, notes FROM transactions WHERE id = ?", (tx_id,)
        ).fetchone()
    finally:
        conn.close()


def _usual(tx_id):
    tx = asyncio.run(tx_svc.get_transaction(tx_id))
    return asyncio.run(usual_category(tx))


# ---------------------------------------------------------------------------
# usual_category
# ---------------------------------------------------------------------------

def test_no_history_is_not_filed(db_path):
    new = _insert(db_path, "2026-12-03 12:00")

    assert _usual(new) is None


def test_one_earlier_use_is_not_enough(db_path):
    _insert(db_path, "2026-12-01 12:00", "Food & Cafes")
    new = _insert(db_path, "2026-12-03 12:00")

    assert _usual(new) is None


def test_two_agreeing_uses_file_it(db_path):
    _insert(db_path, "2026-12-01 12:00", "Food & Cafes")
    _insert(db_path, "2026-12-02 12:00", "Food & Cafes")
    new = _insert(db_path, "2026-12-03 12:00")

    assert _usual(new) == "Food & Cafes"


def test_one_disagreeing_use_among_three_blocks_it(db_path):
    _insert(db_path, "2026-12-01 12:00", "Food & Cafes")
    _insert(db_path, "2026-12-02 12:00", "Groceries")
    _insert(db_path, "2026-12-02 13:00", "Food & Cafes")
    new = _insert(db_path, "2026-12-03 12:00")

    assert _usual(new) is None


def test_only_the_latest_three_count(db_path):
    _insert(db_path, "2026-11-01 12:00", "Groceries")
    _insert(db_path, "2026-11-02 12:00", "Shopping")
    _insert(db_path, "2026-12-01 12:00", "Food & Cafes")
    _insert(db_path, "2026-12-02 12:00", "Food & Cafes")
    _insert(db_path, "2026-12-02 13:00", "Food & Cafes")
    new = _insert(db_path, "2026-12-03 12:00")

    assert _usual(new) == "Food & Cafes"


@pytest.mark.parametrize("category", ["Lent money", "Debt repayment", "Transfer", "Balance adjustment"])
def test_categories_that_need_a_person_or_are_not_spending_are_never_repeated(db_path, category):
    _insert(db_path, "2026-12-01 12:00", category)
    _insert(db_path, "2026-12-02 12:00", category)
    new = _insert(db_path, "2026-12-03 12:00")

    assert _usual(new) is None


def test_other_type_at_the_same_merchant_does_not_count(db_path):
    _insert(db_path, "2026-12-01 12:00", "Refund", tx_type="credit")
    _insert(db_path, "2026-12-02 12:00", "Refund", tx_type="credit")
    new = _insert(db_path, "2026-12-03 12:00")

    assert _usual(new) is None


def test_transfer_rows_do_not_count(db_path):
    _insert(db_path, "2026-12-01 12:00", "Savings", kind="transfer")
    _insert(db_path, "2026-12-02 12:00", "Savings", kind="transfer")
    new = _insert(db_path, "2026-12-03 12:00")

    assert _usual(new) is None


def test_other_merchant_does_not_count(db_path):
    _insert(db_path, "2026-12-01 12:00", "Taxi", merchant="TAXI")
    _insert(db_path, "2026-12-02 12:00", "Taxi", merchant="TAXI")
    new = _insert(db_path, "2026-12-03 12:00")

    assert _usual(new) is None


def test_empty_merchant_is_not_filed(db_path):
    _insert(db_path, "2026-12-01 12:00", "Taxi", merchant="")
    _insert(db_path, "2026-12-02 12:00", "Taxi", merchant="")
    new = _insert(db_path, "2026-12-03 12:00", merchant="")

    assert _usual(new) is None


def test_cash_entry_is_not_filed(db_path):
    _insert(db_path, "2026-12-01 12:00", "Taxi", card="Cash UZS")
    _insert(db_path, "2026-12-02 12:00", "Taxi", card="Cash UZS")
    new = _insert(db_path, "2026-12-03 12:00", card="Cash UZS")

    assert _usual(new) is None


# ---------------------------------------------------------------------------
# apply_usual_category
# ---------------------------------------------------------------------------

def test_apply_sets_the_category(db_path):
    _insert(db_path, "2026-12-01 12:00", "Taxi")
    _insert(db_path, "2026-12-02 12:00", "Taxi")
    new = _insert(db_path, "2026-12-03 12:00", notes="to the airport")

    assert asyncio.run(apply_usual_category(new)) == "Taxi"
    assert _category(db_path, new) == ("Taxi", "to the airport")


def test_apply_keeps_an_existing_category(db_path):
    _insert(db_path, "2026-12-01 12:00", "Taxi")
    _insert(db_path, "2026-12-02 12:00", "Taxi")
    new = _insert(db_path, "2026-12-03 12:00", "Transport")

    assert asyncio.run(apply_usual_category(new)) is None
    assert _category(db_path, new) == ("Transport", None)


def test_apply_on_missing_transaction(db_path):
    assert asyncio.run(apply_usual_category(999)) is None


# ---------------------------------------------------------------------------
# set_category keeps notes (the bot's category buttons use it)
# ---------------------------------------------------------------------------

def test_set_category_keeps_notes(db_path):
    tx_id = _insert(db_path, "2026-12-03 12:00", notes="for the office")

    row = asyncio.run(tx_svc.set_category(tx_id, "Taxi"))

    assert (row["category"], row["notes"]) == ("Taxi", "for the office")
    assert asyncio.run(tx_svc.set_category(999, "Taxi")) is None


# ---------------------------------------------------------------------------
# notify_transaction
# ---------------------------------------------------------------------------

class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(chat_id=1, message_id=100 + len(self.sent))


@pytest.fixture
def bot():
    fake = FakeBot()
    internal.set_bot(fake, "1")
    yield fake
    internal.set_bot(None, None)


def _buttons(markup):
    return [button for row in markup.inline_keyboard for button in row]


def test_notify_files_a_repeat_merchant_and_offers_a_change(db_path, bot):
    _insert(db_path, "2026-12-01 12:00", "Taxi", merchant="TAXI")
    _insert(db_path, "2026-12-02 12:00", "Taxi", merchant="TAXI")
    new = _insert(db_path, "2026-12-03 12:00", merchant="TAXI")
    tx = asyncio.run(tx_svc.get_transaction(new))

    assert asyncio.run(internal.notify_transaction(tx)) is True

    (message,) = bot.sent
    assert "Filed as: Taxi" in message["text"]
    assert message["text"].startswith("\U0001f4b0 New transaction!\n")
    (button,) = _buttons(message["reply_markup"])
    assert button.callback_data == "chg:%d" % new
    assert _category(db_path, new)[0] == "Taxi"
    assert asyncio.run(_remembered(1, 101)) == new


def test_notify_without_history_asks_for_a_category(db_path, bot):
    new = _insert(db_path, "2026-12-03 12:00", merchant="TAXI")
    tx = asyncio.run(tx_svc.get_transaction(new))

    asyncio.run(internal.notify_transaction(tx))

    (message,) = bot.sent
    assert message["text"].endswith("Select category:")
    assert [b.text for b in _buttons(message["reply_markup"])] == EXPENSE_CATEGORIES
    assert _category(db_path, new)[0] is None


def test_notify_files_even_without_a_bot(db_path):
    _insert(db_path, "2026-12-01 12:00", "Taxi", merchant="TAXI")
    _insert(db_path, "2026-12-02 12:00", "Taxi", merchant="TAXI")
    new = _insert(db_path, "2026-12-03 12:00", merchant="TAXI")
    tx = asyncio.run(tx_svc.get_transaction(new))

    assert asyncio.run(internal.notify_transaction(tx)) is False
    assert _category(db_path, new)[0] == "Taxi"


async def _remembered(chat_id, message_id):
    return await bot_messages.find_transaction(chat_id, message_id, "")


def test_plain_notification_text_is_unchanged(db_path):
    # backend/services/bot_messages.py and category_callback parse this text.
    bot = FakeBot()
    tx = {"id": 7, "type": "debit", "amount": 2500.0, "currency": "UZS",
          "merchant": "CAFE", "timestamp": "2026-12-03 12:00"}

    asyncio.run(send_transaction_notification(bot, "1", tx))

    assert bot.sent[0]["text"] == (
        "\U0001f4b0 New transaction!\n"
        "➖ -2,500.00 UZS\n"
        "\U0001f4cd CAFE\n"
        "\U0001f553 2026-12-03 12:00\n"
        "\nSelect category:"
    )


def test_change_callback_data_fits_telegram_limit():
    (button,) = _buttons(change_category_keyboard(10**12))

    assert button.text == "Change category"
    assert len(button.callback_data.encode()) <= TELEGRAM_CALLBACK_DATA_LIMIT


# ---------------------------------------------------------------------------
# bot buttons
# ---------------------------------------------------------------------------

class FakeQuery:
    def __init__(self, data, text):
        self.data = data
        self.message = SimpleNamespace(text=text, chat_id=1, message_id=101)
        self.edits = []

    async def answer(self):
        return None

    async def edit_message_text(self, **kwargs):
        self.edits.append(kwargs)


def _update(query):
    return SimpleNamespace(callback_query=query, effective_chat=SimpleNamespace(id=1))


HEADER = (
    "\U0001f4b0 New transaction!\n"
    "➖ -2,500.00 UZS\n"
    "\U0001f4cd TAXI\n"
    "\U0001f553 2026-12-03 12:00"
)


def test_change_button_shows_all_categories(db_path):
    new = _insert(db_path, "2026-12-03 12:00", "Taxi", merchant="TAXI")
    query = FakeQuery("chg:%d" % new, HEADER + "\n\nFiled as: Taxi, like the last times here.")

    asyncio.run(handlers.change_category_callback(_update(query), None))

    (edit,) = query.edits
    assert edit["text"] == HEADER + "\n\nSelect category:"
    assert [b.text for b in _buttons(edit["reply_markup"])] == EXPENSE_CATEGORIES


def test_change_button_on_missing_transaction(db_path):
    query = FakeQuery("chg:999", HEADER + "\n\nFiled as: Taxi, like the last times here.")

    asyncio.run(handlers.change_category_callback(_update(query), None))

    assert query.edits == [{"text": "Transaction not found."}]


def test_category_button_keeps_notes(db_path):
    new = _insert(db_path, "2026-12-03 12:00", notes="for the office")
    query = FakeQuery("cat:%d:Taxi" % new, HEADER + "\n\nSelect category:")

    asyncio.run(handlers.category_callback(_update(query), None))

    assert _category(db_path, new) == ("Taxi", "for the office")
    assert query.edits[0]["text"].endswith("Categorized as: Taxi")
