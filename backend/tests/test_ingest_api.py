"""Tests for POST /api/ingest/sms against a scratch SQLite database."""

from __future__ import annotations

import asyncio
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import config
from backend.api import ingest
from backend.db.session import run_migrations
from scraper import db as scraper_db

TOKEN = "test-token-123"
PURCHASE = "Purchase, card *1234: 2500,00 UZS, SHOP. Available balance: 5193,11 UZS"


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "test.db")
    monkeypatch.setenv("DB_PATH", path)
    scraper_db.init_db(path)
    asyncio.run(run_migrations())
    return path


@pytest.fixture
def client(db_path, monkeypatch):
    monkeypatch.setattr(config, "INGEST_TOKEN", TOKEN)
    # No bot in tests: notification is skipped, ingest must still succeed.
    monkeypatch.setattr(ingest, "notify_transaction", _no_notify)
    app = FastAPI()
    app.include_router(ingest.router)
    return TestClient(app)


async def _no_notify(tx):
    return False


def _post(client, text, token=TOKEN):
    headers = {"Authorization": "Bearer %s" % token} if token else {}
    return client.post("/api/ingest/sms", json={"text": text}, headers=headers)


def _rows(db_path, sql):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def test_transaction_sms_is_saved_in_tiyin(client, db_path):
    resp = _post(client, PURCHASE)

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "saved"
    rows = _rows(db_path, "SELECT type, amount, currency, card, merchant, balance FROM transactions")
    assert rows == [("debit", 250000, "UZS", "***1234", "SHOP", 519311)]
    assert body["transaction_id"] is not None


@pytest.mark.parametrize("separator", ["\n", "\r\n", " "])
def test_two_line_purchase_sms_is_saved_in_tiyin(client, db_path, separator):
    text = "Purchase" + separator + (
        "2\xa0500 UZS, card *4321, OOO EXAMPLE MERCHANT T. Available: 68\xa0743,74 UZS"
    )

    resp = _post(client, text)

    assert resp.status_code == 200
    assert resp.json()["status"] == "saved"
    rows = _rows(db_path, "SELECT type, description, amount, currency, card, merchant, balance FROM transactions")
    assert rows == [("debit", "Purchase", 250000, "UZS", "***4321", "OOO EXAMPLE MERCHANT T", 6874374)]


def test_cashback_credited_sms_is_saved_as_credit(client, db_path):
    resp = _post(client, "Cashback credited\n1\xa0700 UZS, card *4321. Available: 70\xa0443,74 UZS")

    assert resp.json()["status"] == "saved"
    rows = _rows(db_path, "SELECT type, description, amount, card, merchant, balance FROM transactions")
    assert rows == [("credit", "Cashback credited", 170000, "***4321", "Uzum Bank", 7044374)]


def test_non_transaction_sms_is_kept_raw_only(client, db_path):
    resp = _post(client, "PIN code for your card *1234 has been changed")

    assert resp.json()["status"] == "ignored"
    assert _rows(db_path, "SELECT COUNT(*) FROM raw_messages") == [(1,)]
    assert _rows(db_path, "SELECT COUNT(*) FROM transactions") == [(0,)]


def test_same_sms_twice_is_saved_once(client, db_path):
    _post(client, PURCHASE)
    resp = _post(client, PURCHASE)

    assert resp.json()["status"] == "duplicate"
    assert _rows(db_path, "SELECT COUNT(*) FROM transactions") == [(1,)]


def test_sms_and_push_for_same_payment_are_saved_once(client, db_path):
    # The SMS and the app notification for one payment can differ in
    # whitespace; card + type + amount + balance identifies the payment.
    _post(client, "Card credited\n10\xa0000 UZS from IVANOV IVAN, card *1234. Available: 575\xa0343,74 UZS")
    resp = _post(client, "Card credited 10 000 UZS from IVANOV IVAN, card *1234. Available: 575 343,74 UZS")

    assert resp.json()["status"] == "duplicate"
    assert _rows(db_path, "SELECT COUNT(*) FROM transactions") == [(1,)]


def test_same_amount_with_different_balance_is_a_new_payment(client, db_path):
    _post(client, "Purchase, card *1234: 2500,00 UZS, SHOP. Available balance: 5000,00 UZS")
    resp = _post(client, "Purchase, card *1234: 2500,00 UZS, SHOP. Available balance: 2500,00 UZS")

    assert resp.json()["status"] == "saved"
    assert _rows(db_path, "SELECT COUNT(*) FROM transactions") == [(2,)]


def test_wrong_token_is_rejected(client, db_path):
    resp = _post(client, PURCHASE, token="wrong")

    assert resp.status_code == 401
    assert _rows(db_path, "SELECT COUNT(*) FROM raw_messages") == [(0,)]


def test_missing_token_is_rejected(client):
    assert _post(client, PURCHASE, token=None).status_code == 401


def test_endpoint_disabled_when_token_not_configured(client, monkeypatch):
    monkeypatch.setattr(config, "INGEST_TOKEN", "")

    assert _post(client, PURCHASE, token="").status_code == 503


def test_oversized_text_is_rejected(client):
    assert _post(client, "x" * 2001).status_code == 422
