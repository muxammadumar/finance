"""Tests for the Telegram Mini App API: initData auth and the endpoints."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import sqlite3
import time
from datetime import datetime
from urllib.parse import urlencode

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import config
from backend.api import webapp
from backend.api.webapp_auth import AuthError, verify_init_data
from backend.db.session import run_migrations
from backend.services.ai_entry import TASHKENT
from scraper import db as scraper_db

BOT_TOKEN = "123456:TEST-token"
OWNER_ID = 5527000000


def _init_data(user_id=OWNER_ID, auth_date=None, token=BOT_TOKEN, tamper=False):
    fields = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "query_id": "AAH",
        "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")),
    }
    check = "\n".join("%s=%s" % (k, fields[k]) for k in sorted(fields))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if tamper:
        fields["auth_date"] = str(int(fields["auth_date"]) - 1)
    return urlencode(fields)


# ---------------------------------------------------------------------------
# initData verification
# ---------------------------------------------------------------------------

def test_valid_init_data_returns_user():
    user = verify_init_data(_init_data(), BOT_TOKEN, OWNER_ID)

    assert user["id"] == OWNER_ID


@pytest.mark.parametrize("data", [
    _init_data(tamper=True),
    _init_data(token="999:OTHER"),
    "",
    "hash=abc",
])
def test_bad_signature_rejected(data):
    with pytest.raises(AuthError):
        verify_init_data(data, BOT_TOKEN, OWNER_ID)


def test_other_user_rejected():
    with pytest.raises(AuthError):
        verify_init_data(_init_data(user_id=42), BOT_TOKEN, OWNER_ID)


def test_old_init_data_rejected():
    stale = int(time.time()) - 2 * 24 * 3600

    with pytest.raises(AuthError):
        verify_init_data(_init_data(auth_date=stale), BOT_TOKEN, OWNER_ID)


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "test.db")
    monkeypatch.setenv("DB_PATH", path)
    monkeypatch.setenv("ACCOUNTS", "***1111:Uzcard,Cash UZS:Cash sum,Cash USD:Cash dollars")
    scraper_db.init_db(path)
    asyncio.run(run_migrations())
    return path


@pytest.fixture
def client(db_path, monkeypatch):
    monkeypatch.setattr(config, "BOT_TOKEN", BOT_TOKEN)
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", str(OWNER_ID))
    app = FastAPI()
    app.include_router(webapp.router)
    c = TestClient(app)
    c.headers["Authorization"] = "tma " + _init_data()
    return c


def _insert(db_path, tx_type, amount, card="***1111", timestamp="2026-12-02 20:00",
            category=None, currency="UZS", merchant="CAFE", balance=None):
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO transactions (type, description, amount, currency, card, merchant, "
            "timestamp, raw_message, category, balance) VALUES (?, '', ?, ?, ?, ?, ?, '', ?, ?)",
            (tx_type, amount, currency, card, merchant, timestamp, category, balance),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def test_requests_without_valid_auth_are_rejected(client):
    assert client.get("/api/app/meta", headers={"Authorization": ""}).status_code == 401
    assert client.get("/api/app/meta", headers={"Authorization": "tma " + _init_data(user_id=1)}).status_code == 401


def test_meta_lists_accounts_and_categories(client):
    body = client.get("/api/app/meta").json()

    assert [a["name"] for a in body["accounts"]] == ["***1111", "Cash UZS", "Cash USD"]
    assert "Salary" in body["income_categories"] and "Taxi" in body["expense_categories"]


def test_summary_has_month_balances_and_debts(client, db_path):
    _insert(db_path, "debit", 4160000, category="Food & Cafes", balance=361266766)

    body = client.get("/api/app/summary?month=2026-12").json()

    assert body["month"]["UZS"]["expense_total"] == 41600.0
    assert body["balances"][0]["amount"] == 3612667.66
    assert body["debts"] == []


@pytest.fixture
def december_3rd(monkeypatch):
    """The API's clock on 3 December 2026, Tashkent."""
    monkeypatch.setattr(webapp, "_now", lambda: datetime(2026, 12, 3, 12, 0, tzinfo=TASHKENT))


def test_summary_safe_to_spend_uses_this_months_uzs_income_and_spending(client, db_path, december_3rd):
    _insert(db_path, "credit", 300_000_000, category="Salary")            # 3m
    _insert(db_path, "debit", 10_000_000, category="Food & Cafes")       # 100k
    _insert(db_path, "debit", 2_000, currency="USD", card="Cash USD")    # $20, never mixed in
    _insert(db_path, "debit", 50_000_000, timestamp="2026-11-30 10:00")  # last month

    safe = client.get("/api/app/summary?month=2026-12").json()["safe_to_spend"]

    assert safe == {"status": "ok", "left": 2_900_000.0, "days_left": 29, "per_day": 100_000.0}


def test_summary_safe_to_spend_is_absent_for_another_month(client, db_path, december_3rd):
    _insert(db_path, "credit", 300_000_000, timestamp="2026-11-05 10:00", category="Salary")

    body = client.get("/api/app/summary?month=2026-11").json()

    assert body["safe_to_spend"] is None
    assert body["budgets"] == []


def test_summary_counts_payments_without_a_category_like_the_bot(client, db_path, december_3rd):
    _insert(db_path, "debit", 1_000_000, timestamp="2026-10-20 10:00")
    _insert(db_path, "debit", 1_000_000, timestamp="2026-11-30 10:00")
    _insert(db_path, "credit", 1_000_000, timestamp="2026-11-02 10:00")
    _insert(db_path, "debit", 1_000_000, category="Taxi")

    body = client.get("/api/app/summary?month=2026-12").json()

    assert body["uncategorized"] == {"count": 3, "latest_month": "2026-11"}


def test_summary_with_nothing_uncategorized(client, db_path, december_3rd):
    _insert(db_path, "debit", 1_000_000, category="Taxi")

    body = client.get("/api/app/summary?month=2026-12").json()

    assert body["uncategorized"] == {"count": 0, "latest_month": None}


def test_summary_has_this_months_budgets(client, db_path, december_3rd):
    _insert(db_path, "debit", 12_000_000, category="Taxi")  # 120k
    client.put("/api/app/budgets/Taxi", json={"amount": 100_000})

    budgets = client.get("/api/app/summary?month=2026-12").json()["budgets"]

    assert [(b["category"], b["spent"], b["limit"]) for b in budgets] == [("Taxi", 120_000.0, 100_000.0)]


def test_transactions_filter_and_search(client, db_path):
    _insert(db_path, "debit", 4160000, merchant="EMBASSY FOOD", category="Food & Cafes")
    _insert(db_path, "credit", 1000000, merchant="SALARY CO", category="Salary")
    _insert(db_path, "debit", 500000, merchant="TAXI", timestamp="2026-11-30 10:00")

    december = client.get("/api/app/transactions?month=2026-12").json()
    debits = client.get("/api/app/transactions?month=2026-12&type=debit").json()
    search = client.get("/api/app/transactions?q=embassy").json()

    assert december["total"] == 2
    assert [t["merchant"] for t in debits["transactions"]] == ["EMBASSY FOOD"]
    assert search["transactions"][0]["amount"] == 41600.0


def test_update_category_and_notes(client, db_path):
    tx = _insert(db_path, "debit", 4160000)

    body = client.patch("/api/app/transactions/%d" % tx, json={"category": "Taxi", "notes": "home"}).json()

    assert (body["category"], body["notes"]) == ("Taxi", "home")


def test_split_and_debts_flow(client, db_path):
    tx = _insert(db_path, "debit", 40000000)

    resp = client.post("/api/app/transactions/%d/split" % tx,
                       json={"shares": [{"person": "Ali", "amount": 100000}, {"person": "Temur", "amount": 100000}]})
    assert resp.status_code == 200

    debts = client.get("/api/app/summary?month=2026-12").json()["debts"]
    assert {d["person"]: d["amount"] for d in debts} == {"Ali": 100000.0, "Temur": 100000.0}

    history = client.get("/api/app/debts/ali").json()
    assert history["entries"][0]["amount"] == 100000.0
    assert history["entries"][0]["transaction_id"] == tx

    client.post("/api/app/debts/Ali/settle", json={"currency": "UZS"})
    debts = client.get("/api/app/summary?month=2026-12").json()["debts"]
    assert [d["person"] for d in debts] == ["Temur"]


def test_split_errors_are_400(client, db_path):
    tx = _insert(db_path, "debit", 10000)

    resp = client.post("/api/app/transactions/%d/split" % tx, json={"shares": [{"person": "Ali", "amount": 999}]})

    assert resp.status_code == 400
    assert "more than the payment" in resp.json()["detail"]


def test_add_iou(client):
    resp = client.post("/api/app/debts", json={"person": "Javohir", "direction": "owes_me",
                                               "amount": 100000, "currency": "UZS"})

    assert resp.status_code == 200
    assert client.get("/api/app/debts/javohir").json()["balance"] == [{"currency": "UZS", "amount": 100000.0}]


def test_mark_as_transfer_and_back(client, db_path):
    tx = _insert(db_path, "debit", 1000000)

    assert client.post("/api/app/transactions/%d/kind" % tx, json={"kind": "transfer"}).json()["kind"] == "transfer"
    assert client.post("/api/app/transactions/%d/kind" % tx, json={"kind": None}).json()["kind"] is None


def test_add_cash_expense_entry(client, db_path):
    resp = client.post("/api/app/entries", json={
        "kind": "expense", "amount": 20, "currency": "USD", "account": "Cash USD",
        "category": "Food & Cafes", "description": "dinner", "timestamp": "2026-12-02 21:00"})

    assert resp.status_code == 200
    assert resp.json()["transactions"][0]["card"] == "Cash USD"


def test_set_cash_balance_records_an_uncounted_adjustment(client, db_path):
    _insert(db_path, "debit", 2000000, card="Cash UZS")  # 20k spent from cash already

    body = client.post("/api/app/balances/Cash UZS", json={"amount": 150000}).json()

    cash = {b["account"]: b for b in body["balances"]}["Cash UZS"]
    assert cash["amount"] == 150000.0
    conn = sqlite3.connect(db_path)
    row = conn.execute("SELECT type, amount, kind, category FROM transactions WHERE kind = 'adjustment'").fetchone()
    assert row == ("credit", 17000000, "adjustment", "Balance adjustment")
    month = client.get("/api/app/summary?month=2026-12").json()["month"]
    assert month["UZS"]["income_total"] == 0.0


def test_set_cash_balance_down_and_same_value(client, db_path):
    client.post("/api/app/balances/Cash UZS", json={"amount": 150000})
    body = client.post("/api/app/balances/Cash UZS", json={"amount": 100000}).json()
    assert {b["account"]: b["amount"] for b in body["balances"]}["Cash UZS"] == 100000.0

    again = client.post("/api/app/balances/Cash UZS", json={"amount": 100000})
    assert again.status_code == 200
    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM transactions WHERE kind = 'adjustment'").fetchone() == (2,)


def test_card_balance_cannot_be_set(client):
    resp = client.post("/api/app/balances/***1111", json={"amount": 5})

    assert resp.status_code == 400


def test_unknown_account_balance_is_404(client):
    assert client.post("/api/app/balances/Nope", json={"amount": 5}).status_code == 404


def test_invalid_entry_is_400(client):
    resp = client.post("/api/app/entries", json={
        "kind": "expense", "amount": -5, "currency": "UZS", "account": "Cash UZS"})

    assert resp.status_code == 400
