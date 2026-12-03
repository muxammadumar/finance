"""Tests for the background jobs: the Sunday summary and retrying missed notifications."""

from __future__ import annotations

import asyncio
import sqlite3
import warnings
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend import jobs
from backend.api import internal
from backend.db.session import run_migrations
from backend.services import missed
from scraper import db as scraper_db

TASHKENT = jobs.TASHKENT
# Sunday 6 Dec 2026, 20:00 in Tashkent: the summary of 30 Nov .. 6 Dec is due.
SUNDAY_8PM = datetime(2026, 12, 6, 20, 0, tzinfo=TASHKENT)
WEEK = date(2026, 11, 30)


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "test.db")
    monkeypatch.setenv("DB_PATH", path)
    scraper_db.init_db(path)
    asyncio.run(run_migrations())
    return path


# ---------------------------------------------------------------------------
# due_week / next_run
# ---------------------------------------------------------------------------

def test_due_exactly_at_eight():
    assert jobs.due_week(SUNDAY_8PM, None) == WEEK


def test_not_due_a_minute_before():
    assert jobs.due_week(SUNDAY_8PM - timedelta(minutes=1), None) is None


def test_restart_within_grace_sends_it():
    assert jobs.due_week(SUNDAY_8PM + timedelta(hours=14), "2026-11-23") == WEEK


def test_restart_after_grace_skips_it():
    assert jobs.due_week(SUNDAY_8PM + timedelta(hours=24, minutes=1), "2026-11-23") is None


def test_already_sent_is_not_sent_again():
    assert jobs.due_week(SUNDAY_8PM + timedelta(minutes=5), "2026-11-30") is None


def test_due_week_accepts_utc():
    assert jobs.due_week(SUNDAY_8PM.astimezone(timezone.utc), None) == WEEK


def test_next_run_midweek_is_this_sunday():
    assert jobs.next_run(datetime(2026, 12, 2, 9, 0, tzinfo=TASHKENT)) == SUNDAY_8PM


def test_next_run_on_sunday_afternoon_is_tonight():
    assert jobs.next_run(SUNDAY_8PM - timedelta(hours=3)) == SUNDAY_8PM


def test_next_run_exactly_at_eight_is_next_sunday():
    assert jobs.next_run(SUNDAY_8PM) == SUNDAY_8PM + timedelta(days=7)


# ---------------------------------------------------------------------------
# send_due_summary
# ---------------------------------------------------------------------------

class FakeBot:
    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail

    async def send_message(self, **kwargs):
        if self.fail:
            raise RuntimeError("Telegram is down")
        self.sent.append(kwargs)
        return SimpleNamespace(chat_id=1, message_id=100 + len(self.sent))


def test_summary_is_sent_once(db_path):
    bot = FakeBot()

    first = asyncio.run(jobs.send_due_summary(bot, "1", SUNDAY_8PM))
    second = asyncio.run(jobs.send_due_summary(bot, "1", SUNDAY_8PM + timedelta(hours=1)))

    assert (first, second) == (WEEK, None)
    (message,) = bot.sent
    assert message["chat_id"] == 1
    assert message["text"].startswith("<b>30 Nov – 6 Dec</b>\n")
    assert message["parse_mode"] == "HTML"


def test_sent_week_survives_a_restart(db_path):
    asyncio.run(jobs.send_due_summary(FakeBot(), "1", SUNDAY_8PM))

    assert asyncio.run(jobs.get_state(jobs.LAST_SUMMARY_KEY)) == "2026-11-30"


def test_telegram_failure_does_not_mark_the_week_sent(db_path):
    with pytest.raises(RuntimeError):
        asyncio.run(jobs.send_due_summary(FakeBot(fail=True), "1", SUNDAY_8PM))

    bot = FakeBot()
    assert asyncio.run(jobs.send_due_summary(bot, "1", SUNDAY_8PM + timedelta(minutes=10))) == WEEK
    assert len(bot.sent) == 1


def test_nothing_due_sends_nothing(db_path):
    bot = FakeBot()

    assert asyncio.run(jobs.send_due_summary(bot, "1", SUNDAY_8PM - timedelta(days=2))) is None
    assert bot.sent == []


# ---------------------------------------------------------------------------
# Missed notifications
# ---------------------------------------------------------------------------

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def _created(delta):
    return (NOW - delta).strftime("%Y-%m-%d %H:%M:%S")


def _insert(db_path, created_at=None, category=None, card="***1111", kind=None, linked=None, merchant="CAFE"):
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO transactions (type, description, amount, currency, card, merchant, "
            "timestamp, raw_message, category, kind, linked_tx_id, created_at) "
            "VALUES ('debit', '', 250000, 'UZS', ?, ?, '2026-12-03 16:55', '', ?, ?, ?, ?)",
            (card, merchant, category, kind, linked, created_at or _created(timedelta(minutes=5))),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def _remember(db_path, tx_id):
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("INSERT INTO bot_messages (chat_id, message_id, transaction_id) VALUES (1, 50, ?)", (tx_id,))
        conn.commit()
    finally:
        conn.close()


def _missed():
    return asyncio.run(missed.find_missed(NOW))


def test_recent_card_transaction_is_missed(db_path):
    tx_id = _insert(db_path)

    assert _missed() == [tx_id]


def test_categorised_is_not_missed(db_path):
    _insert(db_path, category="Taxi")

    assert _missed() == []


def test_one_with_a_bot_message_is_not_missed(db_path):
    _remember(db_path, _insert(db_path))

    assert _missed() == []


def test_cash_entry_is_not_missed(db_path):
    _insert(db_path, card="Cash UZS")

    assert _missed() == []


def test_transfer_linked_is_not_missed(db_path):
    other = _insert(db_path, category="Taxi")
    _insert(db_path, linked=other)
    _insert(db_path, kind="exchange")

    assert _missed() == []


def test_younger_than_two_minutes_is_not_missed(db_path):
    _insert(db_path, created_at=_created(timedelta(minutes=1, seconds=59)))

    assert _missed() == []


def test_older_than_two_days_is_not_missed(db_path):
    _insert(db_path, created_at=_created(timedelta(hours=48, seconds=1)))

    assert _missed() == []


def test_missed_are_oldest_first_and_capped(db_path):
    newer = _insert(db_path, created_at=_created(timedelta(minutes=10)))
    older = _insert(db_path, created_at=_created(timedelta(minutes=20)))

    assert asyncio.run(missed.find_missed(NOW, limit=1)) == [older]
    assert _missed() == [older, newer]


@pytest.fixture
def bot():
    fake = FakeBot()
    internal.set_bot(fake, "1")
    yield fake
    internal.set_bot(None, None)


def test_retry_sends_once(db_path, bot):
    _insert(db_path)

    assert asyncio.run(jobs.retry_missed(NOW)) == 1
    assert asyncio.run(jobs.retry_missed(NOW)) == 0
    (message,) = bot.sent
    assert message["parse_mode"] == "HTML"
    assert message["reply_markup"].inline_keyboard


def test_retry_stops_at_the_first_telegram_failure(db_path, bot):
    first = _insert(db_path, created_at=_created(timedelta(minutes=20)), merchant="CAFE")
    second = _insert(db_path, created_at=_created(timedelta(minutes=10)), merchant="TAXI")
    bot.fail = True

    assert asyncio.run(jobs.retry_missed(NOW)) == 0
    assert _missed() == [first, second]

    bot.fail = False
    assert asyncio.run(jobs.retry_missed(NOW)) == 2


def test_retry_without_a_bot_sends_nothing(db_path):
    tx_id = _insert(db_path)

    assert asyncio.run(jobs.retry_missed(NOW)) == 0
    assert _missed() == [tx_id]


def test_retry_is_capped_at_ten(db_path, bot):
    for minutes in range(12):
        _insert(db_path, created_at=_created(timedelta(minutes=10 + minutes)), merchant="SHOP%d" % minutes)

    assert asyncio.run(jobs.retry_missed(NOW)) == jobs.RETRY_BATCH == 10
    assert asyncio.run(jobs.retry_missed(NOW)) == 2


# ---------------------------------------------------------------------------
# Loops
# ---------------------------------------------------------------------------

def _stop_after(calls, delays):
    async def fake_sleep(seconds):
        delays.append(seconds)
        if len(delays) >= calls:
            raise asyncio.CancelledError()
    return fake_sleep


def test_summary_loop_survives_errors(monkeypatch):
    attempts = []
    delays = []

    async def failing(bot, chat_id, now):
        attempts.append(now)
        raise RuntimeError("boom")

    monkeypatch.setattr(jobs, "send_due_summary", failing)
    monkeypatch.setattr(jobs, "_sleep", _stop_after(2, delays))

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(jobs.weekly_summary_loop(FakeBot(), "1"))

    assert len(attempts) == 2
    # After a failure it tries again soon instead of waiting a week.
    assert delays[0] == jobs.SUMMARY_RETRY_SECONDS


def test_retry_loop_survives_errors(monkeypatch):
    attempts = []
    delays = []

    async def failing(now, limit=jobs.RETRY_BATCH):
        attempts.append(now)
        raise RuntimeError("boom")

    monkeypatch.setattr(jobs, "retry_missed", failing)
    monkeypatch.setattr(jobs, "_sleep", _stop_after(3, delays))

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(jobs.missed_notifications_loop())

    assert len(attempts) == 2
    assert delays == [jobs.RETRY_FIRST_DELAY_SECONDS, jobs.RETRY_INTERVAL_SECONDS, jobs.RETRY_INTERVAL_SECONDS]


def test_no_tasks_without_a_bot():
    assert jobs.start(None, "1") == []
    assert jobs.start(FakeBot(), "") == []


def test_start_and_stop_are_clean(db_path):
    async def run():
        tasks = jobs.start(FakeBot(), "1")
        assert len(tasks) == 2
        await asyncio.sleep(0)
        await jobs.stop(tasks)
        return tasks

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        tasks = asyncio.run(run())
    assert all(task.done() for task in tasks)
