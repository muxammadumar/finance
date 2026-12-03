"""Tests for monthly budgets per category: status, alerts, the bot messages, the API."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import date

from backend.bot.notifications import send_budget_alerts
from backend.services import budgets
from backend.tests.test_auto_category import FakeBot
from backend.tests.test_webapp import _insert, client, db_path  # noqa: F401 (fixtures)

UZS = 100  # tiyin per sum


def run(coro):
    return asyncio.run(coro)


def _spend(db_path, amount, category="Food & Cafes", timestamp="2026-12-02 10:00", **kwargs):  # noqa: F811
    return _insert(db_path, "debit", amount * UZS, timestamp=timestamp, category=category, **kwargs)


# ---------------------------------------------------------------------------
# Setting and listing
# ---------------------------------------------------------------------------

def test_set_and_list_budgets(db_path):  # noqa: F811
    run(budgets.set_budget("Taxi", 300_000))
    run(budgets.set_budget("Food & Cafes", 2_000_000))

    assert run(budgets.list_budgets()) == {"Food & Cafes": 2_000_000.0, "Taxi": 300_000.0}


def test_setting_again_replaces_the_limit(db_path):  # noqa: F811
    run(budgets.set_budget("Taxi", 300_000))
    run(budgets.set_budget("Taxi", 400_000))

    assert run(budgets.list_budgets()) == {"Taxi": 400_000.0}


def test_zero_or_none_removes_a_budget(db_path):  # noqa: F811
    run(budgets.set_budget("Taxi", 300_000))
    run(budgets.set_budget("Health", 100_000))

    run(budgets.set_budget("Taxi", 0))
    run(budgets.set_budget("Health", None))

    assert run(budgets.list_budgets()) == {}


def test_amount_is_stored_in_tiyin(db_path):  # noqa: F811
    run(budgets.set_budget("Taxi", 1_500.5))

    conn = sqlite3.connect(db_path)
    (stored,) = conn.execute("SELECT amount FROM budgets WHERE category = 'Taxi'").fetchone()
    conn.close()
    assert stored == 150_050


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

def test_status_counts_spending_against_each_limit(db_path):  # noqa: F811
    run(budgets.set_budget("Food & Cafes", 2_000_000))
    run(budgets.set_budget("Taxi", 100_000))
    _spend(db_path, 1_000_000)
    _spend(db_path, 150_000, category="Taxi")
    _spend(db_path, 900_000, timestamp="2026-11-20 10:00")  # last month

    rows = run(budgets.budget_status(2026, 12, date(2026, 12, 3)))

    assert rows == [
        {"category": "Taxi", "limit": 100_000.0, "spent": 150_000.0, "left": -50_000.0,
         "used": 1.5, "projected": None},
        {"category": "Food & Cafes", "limit": 2_000_000.0, "spent": 1_000_000.0, "left": 1_000_000.0,
         "used": 0.5, "projected": None},
    ]


def test_budget_without_spending_is_listed_empty(db_path):  # noqa: F811
    run(budgets.set_budget("Health", 100_000))

    (row,) = run(budgets.budget_status(2026, 12, date(2026, 12, 3)))

    assert (row["spent"], row["left"], row["used"]) == (0.0, 100_000.0, 0.0)


def test_split_payment_counts_only_the_users_share(db_path):  # noqa: F811
    run(budgets.set_budget("Food & Cafes", 1_000_000))
    tx = _spend(db_path, 300_000)
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE transactions SET shared_amount = ? WHERE id = ?", (200_000 * UZS, tx))
    conn.commit()
    conn.close()

    (row,) = run(budgets.budget_status(2026, 12, date(2026, 12, 3)))

    assert row["spent"] == 100_000.0


def test_transfers_dollars_and_income_do_not_count(db_path):  # noqa: F811
    run(budgets.set_budget("Food & Cafes", 1_000_000))
    transfer = _spend(db_path, 500_000)
    _spend(db_path, 20, currency="USD")
    _insert(db_path, "credit", 700_000 * UZS, category="Food & Cafes")
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE transactions SET kind = 'transfer' WHERE id = ?", (transfer,))
    conn.commit()
    conn.close()

    (row,) = run(budgets.budget_status(2026, 12, date(2026, 12, 3)))

    assert row["spent"] == 0.0


def test_a_budget_on_uncategorized_counts_unfiled_spending(db_path):  # noqa: F811
    run(budgets.set_budget("Uncategorized", 100_000))
    _spend(db_path, 40_000, category=None)

    (row,) = run(budgets.budget_status(2026, 12, date(2026, 12, 3)))

    assert row["spent"] == 40_000.0


def test_projection_only_from_day_seven_of_the_current_month(db_path):  # noqa: F811
    run(budgets.set_budget("Food & Cafes", 2_000_000))
    _spend(db_path, 700_000)

    early = run(budgets.budget_status(2026, 12, date(2026, 12, 6)))[0]
    later = run(budgets.budget_status(2026, 12, date(2026, 12, 7)))[0]
    past = run(budgets.budget_status(2026, 12, date(2027, 1, 15)))[0]

    assert early["projected"] is None
    assert later["projected"] == 3_100_000.0  # 100k a day over 31 days
    assert past["projected"] is None


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------

def test_no_alert_below_eighty_percent(db_path):  # noqa: F811
    run(budgets.set_budget("Food & Cafes", 1_000_000))
    _spend(db_path, 790_000)

    assert run(budgets.due_alerts(2026, 12)) == []


def test_alert_fires_once_per_level_per_month(db_path):  # noqa: F811
    run(budgets.set_budget("Food & Cafes", 1_000_000))
    _spend(db_path, 820_000)

    first = run(budgets.due_alerts(2026, 12))
    second = run(budgets.due_alerts(2026, 12))

    assert [(category, level) for category, level, _ in first] == [("Food & Cafes", 80)]
    assert first[0][2]["spent"] == 820_000.0
    assert second == []


def test_hundred_percent_alert_follows_the_eighty(db_path):  # noqa: F811
    run(budgets.set_budget("Food & Cafes", 1_000_000))
    _spend(db_path, 820_000)
    run(budgets.due_alerts(2026, 12))
    _spend(db_path, 200_000)

    assert [(c, level) for c, level, _ in run(budgets.due_alerts(2026, 12))] == [("Food & Cafes", 100)]


def test_both_levels_are_due_when_one_payment_crosses_both(db_path):  # noqa: F811
    run(budgets.set_budget("Food & Cafes", 1_000_000))
    _spend(db_path, 1_100_000)

    assert [(c, level) for c, level, _ in run(budgets.due_alerts(2026, 12))] == [
        ("Food & Cafes", 80), ("Food & Cafes", 100),
    ]


def test_alerts_fire_again_next_month(db_path):  # noqa: F811
    run(budgets.set_budget("Food & Cafes", 1_000_000))
    _spend(db_path, 900_000, timestamp="2026-12-10 10:00")
    _spend(db_path, 900_000, timestamp="2027-01-10 10:00")

    december = run(budgets.due_alerts(2026, 12))
    january = run(budgets.due_alerts(2027, 1))

    assert [level for _, level, _ in december] == [80]
    assert [level for _, level, _ in january] == [80]


def test_a_removed_budget_raises_no_alert(db_path):  # noqa: F811
    run(budgets.set_budget("Food & Cafes", 1_000_000))
    run(budgets.set_budget("Food & Cafes", None))
    _spend(db_path, 900_000)

    assert run(budgets.due_alerts(2026, 12)) == []


def test_changing_a_limit_lets_its_alerts_fire_again(db_path):  # noqa: F811
    run(budgets.set_budget("Food & Cafes", 1_000_000))
    _spend(db_path, 900_000)
    run(budgets.due_alerts(2026, 12))

    run(budgets.set_budget("Food & Cafes", 1_100_000))

    assert [level for _, level, _ in run(budgets.due_alerts(2026, 12))] == [80]


# ---------------------------------------------------------------------------
# Bot messages
# ---------------------------------------------------------------------------

def test_bot_sends_one_message_per_alert(db_path):  # noqa: F811
    bot = FakeBot()
    run(budgets.set_budget("Food & Cafes", 2_000_000))
    _spend(db_path, 1_640_000, timestamp="2026-12-02 10:00")

    sent = run(send_budget_alerts(bot, "1", today=date(2026, 12, 19)))

    assert sent == 1
    assert bot.sent == [{
        "chat_id": 1,
        "text": "Food & Cafes budget: 82% used, 360,000 UZS left, 12 days to go",
    }]
    assert run(send_budget_alerts(bot, "1", today=date(2026, 12, 19))) == 0


def test_bot_says_over_the_budget(db_path):  # noqa: F811
    bot = FakeBot()
    run(budgets.set_budget("Food & Cafes", 2_000_000))
    _spend(db_path, 1_640_000)
    run(send_budget_alerts(bot, "1", today=date(2026, 12, 19)))
    _spend(db_path, 460_000)

    run(send_budget_alerts(bot, "1", today=date(2026, 12, 20)))

    assert bot.sent[-1]["text"] == "Food & Cafes budget passed by 100,000 UZS"


def test_bot_sends_only_the_higher_level_when_both_are_due(db_path):  # noqa: F811
    bot = FakeBot()
    run(budgets.set_budget("Taxi", 100_000))
    _spend(db_path, 120_000, category="Taxi")

    assert run(send_budget_alerts(bot, "1", today=date(2026, 12, 3))) == 1
    assert bot.sent[0]["text"] == "Taxi budget passed by 20,000 UZS"
    assert run(send_budget_alerts(bot, "1", today=date(2026, 12, 3))) == 0


def test_bot_alerts_only_about_the_current_month(db_path):  # noqa: F811
    bot = FakeBot()
    run(budgets.set_budget("Taxi", 100_000))
    _spend(db_path, 120_000, category="Taxi", timestamp="2026-11-20 10:00")

    assert run(send_budget_alerts(bot, "1", today=date(2026, 12, 3))) == 0


def test_last_day_wording(db_path):  # noqa: F811
    bot = FakeBot()
    run(budgets.set_budget("Taxi", 100_000))
    _spend(db_path, 85_000, category="Taxi", timestamp="2026-12-31 10:00")

    run(send_budget_alerts(bot, "1", today=date(2026, 12, 31)))

    assert bot.sent[0]["text"] == "Taxi budget: 85% used, 15,000 UZS left, last day of the month"


def test_one_day_to_go_and_exactly_used_up(db_path):  # noqa: F811
    bot = FakeBot()
    run(budgets.set_budget("Taxi", 100_000))
    run(budgets.set_budget("Health", 50_000))
    _spend(db_path, 90_000, category="Taxi", timestamp="2026-12-30 10:00")
    _spend(db_path, 50_000, category="Health", timestamp="2026-12-30 10:00")

    run(send_budget_alerts(bot, "1", today=date(2026, 12, 30)))

    assert sorted(m["text"] for m in bot.sent) == [
        "Health budget used up",
        "Taxi budget: 90% used, 10,000 UZS left, 1 day to go",
    ]


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

def test_put_budget_returns_the_list(client, db_path):  # noqa: F811
    response = client.put("/api/app/budgets/Food%20%26%20Cafes", json={"amount": 2_000_000})

    assert response.status_code == 200
    (row,) = response.json()
    assert (row["category"], row["limit"]) == ("Food & Cafes", 2_000_000.0)


def test_put_budget_null_removes_it(client, db_path):  # noqa: F811
    client.put("/api/app/budgets/Taxi", json={"amount": 300_000})

    assert client.put("/api/app/budgets/Taxi", json={"amount": None}).json() == []


def test_put_budget_allows_a_slash_in_the_category(client, db_path):  # noqa: F811
    (row,) = client.put("/api/app/budgets/Bars%2FClubs", json={"amount": 100}).json()

    assert row["category"] == "Bars/Clubs"


def test_put_budget_validates(client, db_path):  # noqa: F811
    assert client.put("/api/app/budgets/Taxi", json={"amount": -1}).status_code == 422
    assert client.put("/api/app/budgets/Taxi", json={"amount": 1e13}).status_code == 422
    assert client.put("/api/app/budgets/%20", json={"amount": 1}).status_code == 400
    assert client.put("/api/app/budgets/" + "x" * 201, json={"amount": 1}).status_code == 400


def test_put_budget_needs_auth(client):  # noqa: F811
    assert client.put("/api/app/budgets/Taxi", json={"amount": 1}, headers={"Authorization": ""}).status_code == 401


def test_stats_endpoint_carries_budgets(client, db_path):  # noqa: F811
    client.put("/api/app/budgets/Taxi", json={"amount": 100_000})
    _spend(db_path, 50_000, category="Taxi", timestamp="2026-11-02 10:00")

    body = client.get("/api/app/stats?month=2026-11").json()

    assert body["budgets"][0]["spent"] == 50_000.0


# ---------------------------------------------------------------------------
# Where alerts are triggered
# ---------------------------------------------------------------------------

def _this_month_stamp():
    from datetime import datetime

    from backend.services.ai_entry import TASHKENT

    return datetime.now(TASHKENT).strftime("%Y-%m-01 08:00")


def test_new_transaction_notification_is_followed_by_an_alert(db_path):  # noqa: F811
    from backend.api import internal
    from backend.services import transactions as tx_svc

    bot = FakeBot()
    internal.set_bot(bot, "1")
    try:
        run(budgets.set_budget("Uncategorized", 100_000))
        new = _spend(db_path, 90_000, category=None, merchant="NEW PLACE", timestamp=_this_month_stamp())

        assert run(internal.notify_transaction(run(tx_svc.get_transaction(new)))) is True
    finally:
        internal.set_bot(None, None)

    assert len(bot.sent) == 2
    assert bot.sent[1]["text"].startswith("Uncategorized budget: 90% used")


class FailingAlertBot(FakeBot):
    async def send_message(self, **kwargs):
        if "budget" in kwargs.get("text", ""):
            raise RuntimeError("Telegram is down")
        return await super().send_message(**kwargs)


def test_a_failing_alert_does_not_fail_the_notification(db_path):  # noqa: F811
    from backend.api import internal
    from backend.services import transactions as tx_svc

    bot = FailingAlertBot()
    internal.set_bot(bot, "1")
    try:
        run(budgets.set_budget("Uncategorized", 100_000))
        new = _spend(db_path, 90_000, category=None, merchant="NEW PLACE", timestamp=_this_month_stamp())

        assert run(internal.notify_transaction(run(tx_svc.get_transaction(new)))) is True
    finally:
        internal.set_bot(None, None)

    assert len(bot.sent) == 1


def test_category_button_is_followed_by_an_alert(db_path):  # noqa: F811
    from types import SimpleNamespace

    from backend.bot import handlers
    from backend.tests.test_auto_category import HEADER, FakeQuery, _update

    bot = FakeBot()
    run(budgets.set_budget("Taxi", 100_000))
    new = _spend(db_path, 95_000, category=None, timestamp=_this_month_stamp())
    query = FakeQuery("cat:%d:Taxi" % new, HEADER + "\n\nSelect category:")

    run(handlers.category_callback(_update(query), SimpleNamespace(bot=bot)))

    (alert,) = bot.sent
    assert alert["text"].startswith("Taxi budget: 95% used")


def test_custom_category_is_followed_by_an_alert(db_path):  # noqa: F811
    from types import SimpleNamespace

    from backend.bot import handlers

    bot = FakeBot()
    run(budgets.set_budget("Hobby", 100_000))
    new = _spend(db_path, 120_000, category=None, timestamp=_this_month_stamp())
    replies = []

    async def reply_text(text, **kwargs):
        replies.append(text)

    handlers._pending_custom_category[1] = new
    update = SimpleNamespace(effective_chat=SimpleNamespace(id=1),
                             message=SimpleNamespace(text="Hobby", reply_text=reply_text))

    run(handlers.text_message(update, SimpleNamespace(bot=bot)))

    assert replies == ["Filed under Hobby ✓"]
    assert [m["text"] for m in bot.sent] == ["Hobby budget passed by 20,000 UZS"]
