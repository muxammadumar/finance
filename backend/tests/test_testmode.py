"""Tests for the local Mini App test mode (tools/testmode.py)."""

from __future__ import annotations

import gzip
import json
import random
import sqlite3
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl

import pytest

from backend.api.webapp_auth import AuthError, verify_init_data
from tools import testmode


def test_signed_init_data_passes_the_production_check():
    token = testmode.make_bot_token()

    user = verify_init_data(testmode.sign_init_data(token, 77), token, 77)

    assert user["id"] == 77


def test_signed_init_data_fails_against_another_token():
    data = testmode.sign_init_data(testmode.make_bot_token(), 77)

    with pytest.raises(AuthError):
        verify_init_data(data, testmode.make_bot_token(), 77)


def test_every_run_invents_a_new_token():
    assert testmode.make_bot_token() != testmode.make_bot_token()


def test_app_url_hash_carries_init_data_and_theme():
    url = testmode.app_url(8000, "a=1&hash=x", "dark")

    fragment = dict(parse_qsl(url.split("#", 1)[1]))
    assert url.startswith("http://127.0.0.1:8000/app/#")
    assert fragment["tgWebAppData"] == "a=1&hash=x"
    assert json.loads(fragment["tgWebAppThemeParams"])["bg_color"] == "#000000"


def test_refuses_the_live_database_directory(tmp_path, monkeypatch):
    live = tmp_path / "live"
    live.mkdir()
    (live / "finance.db").write_bytes(b"")
    monkeypatch.setattr(testmode, "PROTECTED_DIRS", (live,))

    with pytest.raises(testmode.TestModeError):
        testmode.copy_database(live / "finance.db", tmp_path / "work" / "finance.db")


def test_refuses_to_copy_the_working_copy_onto_itself(tmp_path):
    work = tmp_path / "finance.db"
    work.write_bytes(b"")

    with pytest.raises(testmode.TestModeError):
        testmode.copy_database(work, work)


def _db_with(path: Path, cards):
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE transactions (card TEXT)")
    conn.executemany("INSERT INTO transactions VALUES (?)", [(c,) for c in cards])
    conn.commit()
    conn.close()


def _count(path: Path) -> int:
    conn = sqlite3.connect(str(path))
    try:
        return conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    finally:
        conn.close()


def test_copy_leaves_the_source_untouched(tmp_path):
    source = tmp_path / "src.db"
    _db_with(source, ["***0001"])
    work = tmp_path / "work" / "finance.db"

    testmode.copy_database(source, work)
    conn = sqlite3.connect(str(work))
    conn.execute("DELETE FROM transactions")
    conn.commit()
    conn.close()

    assert _count(source) == 1
    assert _count(work) == 0


def test_copy_unpacks_a_gzipped_backup(tmp_path):
    plain = tmp_path / "plain.db"
    _db_with(plain, ["***0001"])
    packed = tmp_path / "backup.db.gz"
    packed.write_bytes(gzip.compress(plain.read_bytes()))

    work = testmode.copy_database(packed, tmp_path / "work" / "finance.db")

    assert _count(work) == 1


def test_accounts_are_the_copy_cards_plus_cash(tmp_path):
    db = tmp_path / "x.db"
    _db_with(db, ["***0002", "Cash UZS", "***0001", "***0001"])

    accounts = testmode.derive_accounts(db)

    assert accounts == "***0001:Card 0001,***0002:Card 0002,Cash UZS:Cash in sum,Cash USD:Cash in dollars"


def test_test_env_pins_every_outbound_secret():
    env = testmode.test_env(Path("/tmp/x.db"), "1:T", "Cash UZS:Cash")

    assert env["BOT_TOKEN"] == "1:T"
    assert env["TELEGRAM_CHAT_ID"] == str(testmode.TEST_OWNER_ID)
    assert env["OPENROUTER_API_KEY"] == ""
    assert env["INGEST_TOKEN"] == ""
    assert env["WEBAPP_URL"] == ""


def test_seed_spans_six_months_with_salary_each_past_fifth():
    rows = testmode.seed_rows(datetime(2026, 12, 3), random.Random(1))

    months = {row[6][:7] for row in rows}
    salaries = [row for row in rows if row[8] == "Salary"]
    assert len(months) == testmode.SEED_MONTHS
    assert len(salaries) == testmode.SEED_MONTHS - 1  # December 5th is still ahead
    assert all(row[4] in testmode.SEED_CARDS for row in rows)


def test_seed_database_builds_a_full_schema(tmp_path):
    work = testmode.seed_database(tmp_path / "seed.db", today=datetime(2026, 12, 3))

    conn = sqlite3.connect(str(work))
    try:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(transactions)")}
        debts = conn.execute("SELECT COUNT(*) FROM debt_entries").fetchone()[0]
    finally:
        conn.close()
    assert {"category", "kind", "shared_amount"} <= columns
    assert debts == 2


def test_seed_has_monthly_regular_payments():
    rows = testmode.seed_rows(datetime(2026, 12, 20), random.Random(1))

    for merchant, _category, amount, day in testmode.SEED_REGULAR:
        paid = [row for row in rows if row[5] == merchant]
        assert [row[6][:10] for row in paid][-2:] == ["2026-11-%02d" % day, "2026-12-%02d" % day]
        assert {row[2] for row in paid} == {amount * 100}


def test_seed_database_has_budgets(tmp_path):
    work = testmode.seed_database(tmp_path / "seed.db", today=datetime(2026, 12, 3))

    conn = sqlite3.connect(str(work))
    try:
        budgets = dict(conn.execute("SELECT category, amount FROM budgets").fetchall())
    finally:
        conn.close()
    assert set(budgets) == {category for category, _ in testmode.SEED_BUDGETS}


def test_seed_database_leaves_some_payments_without_a_category(tmp_path):
    work = testmode.seed_database(tmp_path / "seed.db", today=datetime(2026, 12, 3))

    conn = sqlite3.connect(str(work))
    try:
        rows = conn.execute("SELECT merchant, timestamp FROM transactions WHERE category IS NULL").fetchall()
    finally:
        conn.close()
    assert sorted(m for m, _ in rows) == sorted(m for m, _a, _d in testmode.SEED_UNCATEGORIZED)
    assert all(stamp.startswith("2026-12") for _, stamp in rows)
