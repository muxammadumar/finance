"""Tests for the weekly summary: week bounds, numbers, text and the /week command."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from backend.bot import handlers
from backend.bot.report_text import format_week
from backend.db.session import run_migrations
from backend.services import weekly
from backend.tests.html_check import assert_safe_html
from scraper import db as scraper_db

# Monday 30 Nov .. Sunday 6 Dec 2026: a week spanning two months.
MONDAY = date(2026, 11, 30)


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "test.db")
    monkeypatch.setenv("DB_PATH", path)
    scraper_db.init_db(path)
    asyncio.run(run_migrations())
    return path


def _insert(db_path, timestamp, amount, tx_type="debit", category=None, currency="UZS",
            kind=None, shared=None, merchant="CAFE", card="***1111"):
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO transactions (type, description, amount, currency, card, merchant, "
            "timestamp, raw_message, category, kind, shared_amount) "
            "VALUES (?, 'desc', ?, ?, ?, ?, ?, '', ?, ?, ?)",
            (tx_type, amount, currency, card, merchant, timestamp, category, kind, shared),
        )
        conn.commit()
    finally:
        conn.close()


def _report(start=MONDAY, days=7):
    return asyncio.run(weekly.week_report(start, days))


# ---------------------------------------------------------------------------
# week_bounds
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("day", [date(2026, 11, 30), date(2026, 12, 2), date(2026, 12, 6)])
def test_week_bounds_is_monday_to_sunday(day):
    assert weekly.week_bounds(day) == (date(2026, 11, 30), date(2026, 12, 6))


def test_week_bounds_next_monday_starts_a_new_week():
    assert weekly.week_bounds(date(2026, 12, 7)) == (date(2026, 12, 7), date(2026, 12, 13))


# ---------------------------------------------------------------------------
# week_report
# ---------------------------------------------------------------------------

def test_week_spanning_two_months_counts_both(db_path):
    _insert(db_path, "2026-11-30 00:00", 100000, category="Taxi")
    _insert(db_path, "2026-12-06 23:59", 200000, category="Groceries")
    _insert(db_path, "2026-11-29 23:59", 999900, category="Taxi")   # Sunday before
    _insert(db_path, "2026-12-07 00:00", 999900, category="Taxi")   # Monday after

    report = _report()

    assert report["spending"] == 3000.0
    assert report["start"] == "2026-11-30"
    assert report["end"] == "2026-12-06"


def test_only_the_users_share_of_a_split_counts(db_path):
    _insert(db_path, "2026-12-01 12:00", 900000, category="Food & Cafes", shared=600000)

    report = _report()

    assert report["spending"] == 3000.0
    assert report["top_categories"] == [("Food & Cafes", 3000.0)]
    assert report["largest"]["amount"] == 3000.0


def test_transfers_exchanges_and_debts_are_left_out(db_path):
    _insert(db_path, "2026-12-01 12:00", 100000, category="Taxi")
    _insert(db_path, "2026-12-01 13:00", 500000, kind="transfer", category="Transfer")
    _insert(db_path, "2026-12-01 14:00", 500000, kind="exchange")
    _insert(db_path, "2026-12-01 15:00", 500000, category="Lent money")
    _insert(db_path, "2026-12-01 16:00", 500000, tx_type="credit", category="Debt returned")
    _insert(db_path, "2026-12-01 17:00", 500000, tx_type="credit", kind="transfer")

    report = _report()

    assert report["spending"] == 1000.0
    assert report["income"] == 0.0
    assert report["largest"]["amount"] == 1000.0


def test_income_top_categories_and_largest_payment(db_path):
    _insert(db_path, "2026-12-01 09:00", 5000000, tx_type="credit", category="Salary")
    _insert(db_path, "2026-12-01 12:00", 100000, category="Taxi", merchant="TAXI")
    _insert(db_path, "2026-12-02 12:00", 150000, category="Taxi", merchant="TAXI")
    _insert(db_path, "2026-12-02 13:00", 300000, category="Groceries", merchant="SHOP")
    _insert(db_path, "2026-12-03 13:00", 50000, category="Health", merchant="PHARMACY")
    _insert(db_path, "2026-12-04 13:00", 40000, category="Mobile & Internet", merchant="")

    report = _report()

    assert report["income"] == 50000.0
    assert report["top_categories"] == [("Groceries", 3000.0), ("Taxi", 2500.0), ("Health", 500.0)]
    assert report["largest"] == {"name": "SHOP", "amount": 3000.0, "date": "2026-12-02"}


def test_largest_payment_falls_back_to_description(db_path):
    _insert(db_path, "2026-12-01 12:00", 100000, category="Taxi", merchant="")

    assert _report()["largest"]["name"] == "desc"


def test_uncategorized_count_and_name(db_path):
    _insert(db_path, "2026-12-01 12:00", 100000)
    _insert(db_path, "2026-12-02 12:00", 100000)
    _insert(db_path, "2026-12-03 12:00", 100000, category="Taxi")
    _insert(db_path, "2026-11-20 12:00", 100000)   # another week

    report = _report()

    assert report["uncategorized"] == 2
    assert report["top_categories"][0] == ("Uncategorized", 2000.0)


def test_dollars_are_kept_apart(db_path):
    _insert(db_path, "2026-12-01 12:00", 100000, category="Taxi")
    _insert(db_path, "2026-12-01 13:00", 2000, category="Food & Cafes", currency="USD", card="Cash USD")

    report = _report()

    assert report["spending"] == 1000.0
    assert report["usd_spending"] == 20.0
    assert report["top_categories"] == [("Taxi", 1000.0)]


def test_previous_week_total(db_path):
    _insert(db_path, "2026-11-23 12:00", 200000, category="Taxi")
    _insert(db_path, "2026-12-01 12:00", 100000, category="Taxi")

    assert _report()["previous_spending"] == 2000.0


def test_no_data_before_the_week_means_no_comparison(db_path):
    _insert(db_path, "2026-12-01 12:00", 100000, category="Taxi")

    assert _report()["previous_spending"] is None


def test_week_so_far_compares_with_the_same_days_of_last_week(db_path):
    _insert(db_path, "2026-11-23 12:00", 100000, category="Taxi")   # last Monday
    _insert(db_path, "2026-11-25 12:00", 100000, category="Taxi")   # last Wednesday
    _insert(db_path, "2026-11-26 12:00", 900000, category="Taxi")   # last Thursday
    _insert(db_path, "2026-12-01 12:00", 100000, category="Taxi")

    report = _report(days=3)

    assert report["days"] == 3
    assert report["previous_spending"] == 2000.0


def test_empty_week(db_path):
    report = _report()

    assert report["spending"] == 0.0
    assert report["top_categories"] == []
    assert report["largest"] is None
    assert report["usd_spending"] == 0.0


# ---------------------------------------------------------------------------
# format_week
# ---------------------------------------------------------------------------

def _sample(**changes):
    report = {
        "start": "2026-11-30", "end": "2026-12-06", "days": 7,
        "spending": 880000.0, "previous_spending": 1000000.0, "income": 5000000.0,
        "top_categories": [("Groceries", 300000.0), ("Taxi", 250000.0), ("Health", 50000.0)],
        "largest": {"name": "SHOP", "amount": 300000.0, "date": "2026-12-02"},
        "uncategorized": 0, "usd_spending": 0.0,
    }
    report.update(changes)
    return report


SUNDAY = date(2026, 12, 6)


def _week(**changes):
    text = format_week(_sample(**changes), SUNDAY)
    assert_safe_html(text)
    return text


def test_format_full_week():
    assert _week(usd_spending=20.0, uncategorized=2) == (
        "<b>30 Nov – 6 Dec</b>\n"
        "\n"
        "Spent <b>880,000 UZS</b> · 12% less than the week before\n"
        "Groceries 300,000 · Taxi 250,000 · Health 50,000\n"
        "Largest: SHOP 300,000 on 2 Dec\n"
        "Income 5,000,000 UZS · also spent $20\n"
        "2 payments need a category: /uncategorized"
    )


def test_format_without_dollars_or_uncategorized():
    text = _week()

    assert "$" not in text
    assert "/uncategorized" not in text
    assert text.splitlines()[-1] == "Income 5,000,000 UZS"


def test_format_more_than_the_week_before():
    assert "· 30% more than the week before" in _week(spending=1300000.0)


def test_format_same_as_the_week_before():
    assert "Spent <b>1,000,000 UZS</b> · same as the week before" in _week(spending=1000000.0)


def test_format_without_a_previous_week():
    text = _week(previous_spending=None)

    assert "week before" not in text
    assert "Spent <b>880,000 UZS</b>\n" in text


def test_format_previous_week_with_nothing_spent_has_no_percentage():
    assert "week before" not in _week(previous_spending=0.0)


def test_format_nothing_spent():
    text = _week(spending=0.0, top_categories=[], largest=None, income=0.0)

    assert text == "<b>30 Nov – 6 Dec</b>\n\nNo spending this week"


def test_format_only_dollars_spent():
    text = _week(spending=0.0, top_categories=[], largest=None, income=0.0, usd_spending=20.5)

    assert text == "<b>30 Nov – 6 Dec</b>\n\nSpent <b>$20.50</b>"


def test_format_dollars_without_income():
    assert _week(income=0.0, usd_spending=20.0).splitlines()[-1] == "Also spent $20"


def test_format_one_uncategorized():
    assert _week(uncategorized=1).endswith("\n1 payment needs a category: /uncategorized")


def test_format_escapes_names():
    text = _week(top_categories=[("A&B <x>", 1.0)], largest={"name": "A&B <x>", "amount": 1.0, "date": "2026-12-02"})

    assert "A&amp;B &lt;x&gt; 1" in text
    assert "Largest: A&amp;B &lt;x&gt; 1 on 2 Dec" in text


def test_format_week_so_far():
    text = format_week(_sample(days=3, end="2026-12-02"), date(2026, 12, 2))

    assert text.splitlines()[0] == "<b>This week so far, 30 Nov – 2 Dec</b>"
    assert "12% less than the same days last week" in text


def test_format_week_across_years():
    text = format_week(_sample(start="2026-12-28", end="2027-01-03"), date(2027, 1, 3))

    assert text.splitlines()[0] == "<b>28 Dec 2026 – 3 Jan 2027</b>"


def test_format_week_of_another_year():
    text = format_week(_sample(start="2025-12-01", end="2025-12-07"), date(2026, 12, 3))

    assert text.splitlines()[0] == "<b>1 Dec – 7 Dec 2025</b>"


# ---------------------------------------------------------------------------
# /week
# ---------------------------------------------------------------------------

class FakeMessage:
    def __init__(self):
        self.replies = []
        self.kwargs = []

    async def reply_text(self, text, **kwargs):
        self.replies.append(text)
        self.kwargs.append(kwargs)


def _run_week(monkeypatch, args, now):
    calls = []

    async def fake_report(start, days=7):
        calls.append((start, days))
        return _sample(start=start.isoformat(), days=days)

    monkeypatch.setattr(handlers.weekly, "week_report", fake_report)
    monkeypatch.setattr(handlers, "_today", lambda: now)
    message = FakeMessage()
    update = SimpleNamespace(message=message)
    asyncio.run(handlers.week_command(update, SimpleNamespace(args=args)))
    return calls, message


def test_week_command_shows_this_week_so_far(monkeypatch):
    calls, message = _run_week(monkeypatch, [], date(2026, 12, 2))

    assert calls == [(date(2026, 11, 30), 3)]
    assert message.replies[0].startswith("<b>This week so far, 30 Nov")


def test_week_command_sends_html(monkeypatch):
    _, message = _run_week(monkeypatch, [], date(2026, 12, 2))

    assert message.kwargs == [{"parse_mode": "HTML"}]


def test_week_command_on_sunday_is_the_whole_week(monkeypatch):
    calls, _ = _run_week(monkeypatch, [], date(2026, 12, 6))

    assert calls == [(date(2026, 11, 30), 7)]


def test_week_command_last(monkeypatch):
    calls, _ = _run_week(monkeypatch, ["last"], date(2026, 12, 2))

    assert calls == [(date(2026, 11, 23), 7)]


def test_week_command_bad_argument(monkeypatch):
    calls, message = _run_week(monkeypatch, ["soon"], date(2026, 12, 2))

    assert calls == []
    assert message.replies == ["Use /week or /week last"]


def test_week_is_in_the_menu():
    assert "week" in [c.command for c in handlers.BOT_COMMANDS]


def test_today_is_a_date():
    assert isinstance(handlers._today(), date)
    assert not isinstance(handlers._today(), datetime)
