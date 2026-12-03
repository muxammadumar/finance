"""Tests for what the bot says: typed entries, replies, Save/Cancel, commands.

All data here is invented.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest

from backend.bot import fmt, handlers
from backend.services.ai_entry import AIEntryError, Entry, ReplyAction, describe_entry, describe_reply
from backend.services.manual_entry import EntrySaveError
from backend.tests.html_check import assert_safe_html, visible

NOW = datetime(2026, 12, 3, 19, 40, tzinfo=fmt.TASHKENT)
ACCOUNTS = {"***1111": "Uzcard", "***2222": "***2222", "Cash UZS": "Cash in sum", "Cash USD": "Cash in dollars"}
NASTY = "A&B <x>"
ESCAPED = "A&amp;B &lt;x&gt;"


def _entry(**changes):
    data = {"kind": "expense", "amount": 20.0, "currency": "USD", "account": "Cash USD",
            "category": "Food & Cafes", "description": "dinner", "timestamp": "2026-12-03 19:00"}
    data.update(changes)
    return Entry(**data)


def _describe(entry):
    text = describe_entry(entry, ACCOUNTS, NOW)
    assert_safe_html(text)
    return text


# ---------------------------------------------------------------------------
# describe_entry
# ---------------------------------------------------------------------------

def test_expense():
    assert _describe(_entry()) == (
        "<b>Spent $20</b> from Cash in dollars · Food &amp; Cafes\n"
        "dinner · Today 19:00"
    )


def test_income_typed_just_now_has_no_second_line():
    entry = _entry(kind="income", amount=5000000.0, currency="UZS", account="***1111",
                   category="Salary", description="", timestamp="2026-12-03 19:40")

    assert _describe(entry) == "<b>Received 5,000,000 UZS</b> to Uzcard · Salary"


def test_transfer_uses_labels_and_names():
    entry = _entry(kind="transfer", amount=500000.0, currency="UZS", account="***2222",
                   to_account="Cash UZS", to_amount=500000.0, to_currency="UZS",
                   category="Transfer", description="", timestamp="2026-12-03 19:39")

    assert _describe(entry) == "<b>Move 500,000 UZS</b> · ***2222 → Cash in sum"


def test_exchange():
    entry = _entry(kind="exchange", amount=100.0, currency="USD", account="Cash USD",
                   to_account="Cash UZS", to_amount=1200000.0, to_currency="UZS",
                   category="Exchange", description="", timestamp="2026-12-03 19:40")

    assert _describe(entry) == (
        "<b>Exchange $100 → 1,200,000 UZS</b> · rate 12,000\n"
        "Cash in dollars → Cash in sum"
    )


def test_exchange_from_sum_with_a_note_and_an_odd_rate():
    entry = _entry(kind="exchange", amount=1234567.0, currency="UZS", account="Cash UZS",
                   to_account="Cash USD", to_amount=100.0, to_currency="USD",
                   category="Exchange", description="bazaar", timestamp="2026-12-02 10:00")

    assert _describe(entry) == (
        "<b>Exchange 1,234,567 UZS → $100</b> · rate 12,345.67\n"
        "Cash in sum → Cash in dollars · bazaar · Yesterday 10:00"
    )


def test_debt_owed_to_me():
    entry = _entry(kind="debt", amount=100000.0, currency="UZS", account="Cash UZS", category="Debt",
                   description="", timestamp="2026-12-03 19:40", person="Ali", direction="owes_me")

    assert _describe(entry) == "<b>Ali owes you 100,000 UZS</b>\nNo payment is recorded, only the debt"


def test_debt_i_owe_with_a_note():
    entry = _entry(kind="debt", amount=100000.0, currency="UZS", account="Cash UZS", category="Debt",
                   description="lunch", timestamp="2026-12-03 19:40", person="Ali", direction="i_owe")

    assert _describe(entry) == (
        "<b>You owe Ali 100,000 UZS</b>\nlunch\nNo payment is recorded, only the debt")


def test_expense_to_a_person():
    entry = _entry(amount=300000.0, currency="UZS", account="Cash UZS", category="Lent money",
                   description="", timestamp="2026-12-03 19:40", person="Ali")

    assert _describe(entry) == "<b>Spent 300,000 UZS</b> from Cash in sum · Lent money · Ali"


def test_entry_escapes_everything_typed():
    entry = _entry(description=NASTY, category=NASTY, person=NASTY, account="Cash USD")
    accounts = dict(ACCOUNTS, **{"Cash USD": NASTY})

    text = describe_entry(entry, accounts, NOW)

    assert_safe_html(text)
    assert NASTY in visible(text)
    assert text.count(ESCAPED) == 4


def test_debt_escapes_the_person():
    entry = _entry(kind="debt", currency="UZS", account="Cash UZS", category="Debt",
                   person=NASTY, direction="owes_me")

    assert ESCAPED in _describe(entry)


# ---------------------------------------------------------------------------
# describe_reply
# ---------------------------------------------------------------------------

TX = {"id": 7, "type": "debit", "amount": 300000.0, "currency": "UZS", "merchant": "CAFE",
      "timestamp": "2026-12-03 13:20"}


def _reply(action, tx=TX):
    text = describe_reply(action, tx)
    assert_safe_html(text)
    return text


def test_split():
    action = ReplyAction(action="split", shares=[("Ali", 100000.0), ("Temur", 100000.0)])

    assert _reply(action) == "<b>Split 300,000 UZS</b> · CAFE\nAli 100,000 · Temur 100,000 · you 100,000"


def test_split_without_my_share_or_merchant():
    action = ReplyAction(action="split", shares=[("Ali", 150000.0), ("Temur", 150000.0)])

    assert _reply(action, dict(TX, merchant=None)) == "<b>Split 300,000 UZS</b>\nAli 150,000 · Temur 150,000"


def test_split_escapes_names_and_merchant():
    action = ReplyAction(action="split", shares=[(NASTY, 100000.0)])

    assert _reply(action, dict(TX, merchant=NASTY)).count(ESCAPED) == 2


@pytest.mark.parametrize("debt_type, expected", [
    ("lent", "You lent Ali 300,000 UZS"),
    ("returned", "Ali paid you back 300,000 UZS"),
    ("borrowed", "You borrowed 300,000 UZS from Ali"),
    ("repaid", "You paid Ali back 300,000 UZS"),
])
def test_debt_marking(debt_type, expected):
    assert _reply(ReplyAction(action="debt", person="Ali", debt_type=debt_type)) == expected


def test_debt_marking_escapes_the_person():
    assert ESCAPED in _reply(ReplyAction(action="debt", person=NASTY, debt_type="lent"))


# ---------------------------------------------------------------------------
# Proposals and Save / Cancel
# ---------------------------------------------------------------------------

class FakeMessage:
    def __init__(self, text="", reply_to=None):
        self.text = text
        self.reply_to_message = reply_to
        self.replies = []

    async def reply_text(self, text, **kwargs):
        self.replies.append(dict(kwargs, text=text))
        return SimpleNamespace(edit_text=self._edit)

    async def _edit(self, text, **kwargs):
        self.replies.append(dict(kwargs, text=text, edited=True))


def _message_update(text):
    message = FakeMessage(text)
    return SimpleNamespace(message=message, effective_chat=SimpleNamespace(id=1)), message


def test_typed_entry_proposal_has_coloured_buttons(monkeypatch):
    async def fake_parse(text, accounts, now, api_key, model):
        return _entry(description=NASTY)

    monkeypatch.setattr(handlers, "parse_text", fake_parse)
    update, message = _message_update("spent 20$ on dinner")

    asyncio.run(handlers.text_message(update, None))

    (reply,) = message.replies
    assert reply["parse_mode"] == "HTML"
    assert_safe_html(reply["text"])
    assert reply["text"].startswith("<b>Spent $20</b>")
    save, cancel = reply["reply_markup"].inline_keyboard[0]
    assert (save.text, save.to_dict()["style"]) == ("Save", "success")
    assert (cancel.text, cancel.to_dict()["style"]) == ("Cancel", "danger")
    assert save.callback_data.startswith("ai:save:")
    handlers._pending_entries.clear()


@pytest.mark.parametrize("error", [
    "I did not understand. Try: spent 20k on taxi",
    "Typed entries are switched off on the server",
])
def test_typed_entry_error_is_said_plainly(monkeypatch, error):
    async def fake_parse(*args, **kwargs):
        raise AIEntryError(error)

    monkeypatch.setattr(handlers, "parse_text", fake_parse)
    update, message = _message_update("hello")

    asyncio.run(handlers.text_message(update, None))

    assert message.replies == [{"text": error}]


class FakeQuery:
    def __init__(self, data, text_html):
        self.data = data
        self.message = SimpleNamespace(text=visible(text_html), text_html=text_html, chat_id=1, message_id=50)
        self.edits = []

    async def answer(self):
        return None

    async def edit_message_text(self, text, **kwargs):
        self.edits.append(dict(kwargs, text=text))


PROPOSAL = "<b>Spent $20</b> from Cash in dollars · Food &amp; Cafes"


def _press(callback, data, text_html=PROPOSAL):
    query = FakeQuery(data, text_html)
    asyncio.run(callback(SimpleNamespace(callback_query=query, effective_chat=SimpleNamespace(id=1)), None))
    (edit,) = query.edits
    assert edit["parse_mode"] == "HTML"
    assert_safe_html(edit["text"])
    return edit["text"]


def test_entry_expired():
    assert _press(handlers.ai_entry_callback, "ai:save:gone") == PROPOSAL + "\nExpired. Send it again"


def test_entry_cancelled():
    handlers._pending_entries["k1"] = _entry()

    assert _press(handlers.ai_entry_callback, "ai:cancel:k1") == PROPOSAL + "\nCancelled"


def test_entry_saved_is_remembered(monkeypatch):
    remembered = []

    async def fake_save(entry):
        return [{"id": 42}]

    async def fake_remember(chat_id, message_id, tx_id):
        remembered.append((chat_id, message_id, tx_id))

    monkeypatch.setattr(handlers, "save_entry", fake_save)
    monkeypatch.setattr(handlers.bot_messages, "remember", fake_remember)
    handlers._pending_entries["k2"] = _entry()

    assert _press(handlers.ai_entry_callback, "ai:save:k2") == PROPOSAL + "\nSaved ✓"
    assert remembered == [(1, 50, 42)]


def test_debt_entry_saved(monkeypatch):
    async def fake_save(entry):
        return []

    monkeypatch.setattr(handlers, "save_entry", fake_save)
    handlers._pending_entries["k3"] = _entry()

    assert _press(handlers.ai_entry_callback, "ai:save:k3").endswith("\nSaved ✓")


def test_entry_not_saved_escapes_the_reason(monkeypatch):
    async def fake_save(entry):
        raise EntrySaveError("The bank has not reported %s yet" % NASTY)

    monkeypatch.setattr(handlers, "save_entry", fake_save)
    handlers._pending_entries["k4"] = _entry()

    text = _press(handlers.ai_entry_callback, "ai:save:k4")

    assert text == PROPOSAL + "\nNot saved: The bank has not reported %s yet" % ESCAPED


def test_status_on_a_message_without_text_html_is_escaped():
    query = FakeQuery("ai:save:gone", "")
    query.message = SimpleNamespace(text="old <plain> & text", chat_id=1, message_id=50)

    asyncio.run(handlers.ai_entry_callback(
        SimpleNamespace(callback_query=query, effective_chat=SimpleNamespace(id=1)), None))

    assert query.edits[0]["text"] == "old &lt;plain&gt; &amp; text\nExpired. Send it again"


def test_reply_expired():
    assert _press(handlers.reply_action_callback, "rp:save:gone").endswith("\nExpired. Reply again")


def test_reply_cancelled():
    handlers._pending_replies["r1"] = (7, ReplyAction(action="debt", person="Ali", debt_type="lent"))

    assert _press(handlers.reply_action_callback, "rp:cancel:r1").endswith("\nCancelled")


def test_reply_saved_and_not_saved(monkeypatch):
    async def fake_record(tx_id, person, debt_type):
        if person == NASTY:
            raise handlers.debts.DebtError("No %s" % NASTY)

    monkeypatch.setattr(handlers.debts, "record_debt_payment", fake_record)
    handlers._pending_replies["r2"] = (7, ReplyAction(action="debt", person="Ali", debt_type="lent"))
    handlers._pending_replies["r3"] = (7, ReplyAction(action="debt", person=NASTY, debt_type="lent"))

    assert _press(handlers.reply_action_callback, "rp:save:r2").endswith("\nSaved ✓")
    assert _press(handlers.reply_action_callback, "rp:save:r3").endswith("\nNot saved: No %s" % ESCAPED)


def test_reply_proposal(monkeypatch):
    async def fake_get(tx_id):
        return dict(TX, id=tx_id)

    async def fake_find(chat_id, message_id, text):
        return 7

    async def fake_parse(text, tx, api_key, model):
        return ReplyAction(action="split", shares=[("Ali", 100000.0)])

    monkeypatch.setattr(handlers.svc, "get_transaction", fake_get)
    monkeypatch.setattr(handlers.bot_messages, "find_transaction", fake_find)
    monkeypatch.setattr(handlers, "parse_reply", fake_parse)
    replied = SimpleNamespace(chat_id=1, message_id=5, text="whatever")
    message = FakeMessage("split with Ali", reply_to=replied)

    asyncio.run(handlers.text_message(SimpleNamespace(message=message, effective_chat=SimpleNamespace(id=1)), None))

    (reply,) = message.replies
    assert reply["text"] == "<b>Split 300,000 UZS</b> · CAFE\nAli 100,000 · you 200,000"
    assert reply["parse_mode"] == "HTML"
    styles = [b.to_dict().get("style") for b in reply["reply_markup"].inline_keyboard[0]]
    assert styles == ["success", "danger"]
    handlers._pending_replies.clear()


def test_reply_to_a_deleted_transaction(monkeypatch):
    async def fake_get(tx_id):
        return None

    async def fake_find(chat_id, message_id, text):
        return 7

    monkeypatch.setattr(handlers.svc, "get_transaction", fake_get)
    monkeypatch.setattr(handlers.bot_messages, "find_transaction", fake_find)
    message = FakeMessage("split", reply_to=SimpleNamespace(chat_id=1, message_id=5, text=""))

    asyncio.run(handlers.text_message(SimpleNamespace(message=message, effective_chat=SimpleNamespace(id=1)), None))

    assert message.replies == [{"text": "That transaction no longer exists"}]


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def test_start_is_short_and_folds_the_examples():
    update, message = _message_update("/start")

    asyncio.run(handlers.start_command(update, None))

    (reply,) = message.replies
    assert reply["parse_mode"] == "HTML"
    assert_safe_html(reply["text"])
    assert reply["text"].startswith("I track your money.\n")
    assert "<blockquote expandable>spent 20$ cash on dinner\n" in reply["text"]
    assert reply["text"].endswith("/month /week /balance /debts /uncategorized")


def test_uncategorized_when_nothing_is_left(monkeypatch):
    async def fake_rows():
        return []

    monkeypatch.setattr(handlers.svc, "get_uncategorized", fake_rows)
    update, message = _message_update("/uncategorized")

    asyncio.run(handlers.uncategorized_command(update, SimpleNamespace(bot=None)))

    assert message.replies == [{"text": "Nothing left to file"}]


def test_uncategorized_says_how_many_more(monkeypatch):
    sent = []

    async def fake_rows():
        return [{"id": i} for i in range(12)]

    async def fake_send(bot, chat_id, tx):
        sent.append(tx["id"])

    monkeypatch.setattr(handlers.svc, "get_uncategorized", fake_rows)
    monkeypatch.setattr(handlers, "send_transaction_notification", fake_send)
    update, message = _message_update("/uncategorized")

    asyncio.run(handlers.uncategorized_command(update, SimpleNamespace(bot=None)))

    assert sent == list(range(10))
    assert message.replies == [{"text": "2 more. Send /uncategorized again after these"}]


def test_month_usage(monkeypatch):
    update, message = _message_update("/month soon")

    asyncio.run(handlers.month_command(update, SimpleNamespace(args=["soon"])))

    assert message.replies == [{"text": "Use /month or /month 2026-11"}]


def test_month_is_sent_as_html(monkeypatch):
    async def fake_report(year, month):
        return {}

    monkeypatch.setattr(handlers.reports, "month_report", fake_report)
    update, message = _message_update("/month 2026-11")

    asyncio.run(handlers.month_command(update, SimpleNamespace(args=["2026-11"])))

    assert message.replies == [{"text": "<b>November 2026</b>: nothing yet", "parse_mode": "HTML"}]


def test_command_descriptions_are_short():
    descriptions = {c.command: c.description for c in handlers.BOT_COMMANDS}

    assert descriptions == {
        "month": "This month",
        "week": "This week",
        "balance": "Balances",
        "debts": "Debts",
        "uncategorized": "Payments to file",
        "start": "How it works",
    }


def test_voice_too_long():
    voice = SimpleNamespace(duration=61)
    message = FakeMessage()
    message.voice, message.audio = voice, None

    asyncio.run(handlers.voice_message(SimpleNamespace(message=message), None))

    assert message.replies == [{"text": "Voice messages can be up to 60 seconds"}]
