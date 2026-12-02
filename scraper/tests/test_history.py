"""Tests for the history fetch start date (TRACK_FROM)."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from scraper import db, listener
from scraper.listener import fetch_history, parse_track_from

CHAT_ID = 42


class FakeClient:
    """Stands in for TelegramClient: records iter_messages kwargs."""

    def __init__(self, messages):
        self.messages = messages
        self.iter_kwargs = None

    async def get_entity(self, name):
        return SimpleNamespace(id=CHAT_ID)

    def iter_messages(self, **kwargs):
        self.iter_kwargs = kwargs

        async def gen():
            for message in self.messages:
                yield message

        return gen()


def _message(msg_id, when):
    return SimpleNamespace(id=msg_id, chat_id=CHAT_ID, text="not a transaction", date=when)


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "test.db")
    db.init_db(path)
    return path


def _saved_ids(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return [r[0] for r in conn.execute("SELECT telegram_message_id FROM raw_messages ORDER BY 1")]
    finally:
        conn.close()


def test_parse_track_from_is_midnight_in_tashkent():
    since = parse_track_from("2026-12-01")

    # 2026-12-01 00:00 in Tashkent (UTC+5) is 2026-11-30 19:00 UTC.
    assert since.astimezone(timezone.utc) == datetime(2026, 11, 30, 19, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("value", [None, "", "   "])
def test_parse_track_from_empty_means_no_limit(value):
    assert parse_track_from(value) is None


def test_parse_track_from_rejects_bad_dates():
    with pytest.raises(ValueError):
        parse_track_from("01.12.2026")


def test_fresh_db_starts_from_track_from_and_skips_older(db_path):
    since = parse_track_from("2026-12-01")
    client = FakeClient([
        _message(1, datetime(2026, 11, 30, 18, 59, tzinfo=timezone.utc)),
        _message(2, datetime(2026, 11, 30, 19, 1, tzinfo=timezone.utc)),
    ])

    asyncio.run(fetch_history(client, db_path, "bot", since=since))

    assert client.iter_kwargs["offset_date"] == since
    assert client.iter_kwargs["reverse"] is True
    assert _saved_ids(db_path) == [2]


def test_existing_data_resumes_from_last_message_id(db_path):
    db.save_raw_message(db_path, "old", telegram_message_id=7, chat_id=CHAT_ID)
    client = FakeClient([])

    asyncio.run(fetch_history(client, db_path, "bot", since=parse_track_from("2026-12-01")))

    assert client.iter_kwargs["min_id"] == 7
    assert "offset_date" not in client.iter_kwargs


CARDXABAR_CREDIT = (
    "\U0001f7e2 Perevod na kartu\n"
    "➕ 200 000.00 UZS\n"
    "\U0001f4b3 ***1111\n"
    "\U0001f4cd SHOP, UZ\n"
    "\U0001f553 01.12.26 17:59\n"
    "\U0001f4b5 250 000.00 UZS"
)


def _count(db_path, table):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0]
    finally:
        conn.close()


def _cardxabar(msg_id, text=CARDXABAR_CREDIT):
    return SimpleNamespace(id=msg_id, chat_id=CHAT_ID, text=text, date=None)


def test_ignored_card_is_kept_raw_but_not_as_transaction(db_path, monkeypatch):
    monkeypatch.setenv("IGNORED_CARDS", "***9999, ***1111")
    notified = []
    monkeypatch.setattr(listener, "_notify_backend", lambda *a: notified.append(a))

    asyncio.run(listener.process_message(db_path, _cardxabar(1)))

    assert _count(db_path, "raw_messages") == 1
    assert _count(db_path, "transactions") == 0
    assert notified == []


def test_other_cards_are_still_saved(db_path, monkeypatch):
    monkeypatch.setenv("IGNORED_CARDS", "***9999")
    monkeypatch.setattr(listener, "_notify_backend", lambda *a: None)

    asyncio.run(listener.process_message(db_path, _cardxabar(1)))

    assert _count(db_path, "transactions") == 1


def test_no_track_from_fetches_everything(db_path):
    client = FakeClient([_message(1, datetime(2020, 1, 1, tzinfo=timezone.utc))])

    asyncio.run(fetch_history(client, db_path, "bot"))

    assert "offset_date" not in client.iter_kwargs
    assert _saved_ids(db_path) == [1]
