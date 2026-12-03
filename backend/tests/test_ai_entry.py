"""Tests for turning the AI's JSON reply into a validated entry."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime

import httpx
import pytest

from backend.services import ai_entry
from backend.services.accounts import parse_accounts
from backend.services.ai_entry import AIEntryError, build_entry, parse_text

ACCOUNTS = parse_accounts("***1111:Uzcard,***2222:Visa,Cash UZS:Cash sum,Cash USD:Cash dollars")
NOW = datetime(2026, 12, 2, 21, 0, tzinfo=ai_entry.TASHKENT)


def _data(**overrides):
    base = {
        "kind": "expense",
        "amount": 20,
        "currency": "USD",
        "account": "Cash USD",
        "to_account": None,
        "to_amount": None,
        "to_currency": None,
        "category": "Food & Cafes",
        "description": "dinner",
        "timestamp": None,
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# accounts
# ---------------------------------------------------------------------------

def test_parse_accounts_keeps_order_and_labels():
    assert ACCOUNTS == {
        "***1111": "Uzcard",
        "***2222": "Visa",
        "Cash UZS": "Cash sum",
        "Cash USD": "Cash dollars",
    }


def test_parse_accounts_defaults_to_cash_only():
    assert list(parse_accounts("")) == ["Cash UZS", "Cash USD"]


# ---------------------------------------------------------------------------
# build_entry
# ---------------------------------------------------------------------------

def test_expense_defaults_timestamp_to_now():
    entry = build_entry(_data(), ACCOUNTS, NOW)

    assert entry.kind == "expense"
    assert entry.amount == 20
    assert entry.currency == "USD"
    assert entry.account == "Cash USD"
    assert entry.category == "Food & Cafes"
    assert entry.timestamp == "2026-12-02 21:00"


def test_explicit_past_timestamp_is_kept():
    entry = build_entry(_data(timestamp="2026-12-01 13:30"), ACCOUNTS, NOW)

    assert entry.timestamp == "2026-12-01 13:30"


def test_far_future_timestamp_is_rejected():
    with pytest.raises(AIEntryError):
        build_entry(_data(timestamp="2026-12-25 10:00"), ACCOUNTS, NOW)


def test_unknown_category_falls_back_to_other():
    entry = build_entry(_data(category="Groceries & Stuff"), ACCOUNTS, NOW)

    assert entry.category == "Other"


def test_income_uses_income_categories():
    entry = build_entry(
        _data(kind="income", amount=500000, currency="UZS", account="Cash UZS", category="Debt returned"),
        ACCOUNTS,
        NOW,
    )

    assert entry.category == "Debt returned"


def test_expense_category_on_income_falls_back_to_other():
    entry = build_entry(_data(kind="income", category="Taxi"), ACCOUNTS, NOW)

    assert entry.category == "Other"


def test_unknown_account_is_rejected():
    with pytest.raises(AIEntryError):
        build_entry(_data(account="***9999"), ACCOUNTS, NOW)


@pytest.mark.parametrize("amount", [0, -5])
def test_non_positive_amount_is_rejected(amount):
    with pytest.raises(AIEntryError):
        build_entry(_data(amount=amount), ACCOUNTS, NOW)


def test_not_a_transaction_is_rejected():
    with pytest.raises(AIEntryError):
        build_entry(_data(kind="unknown"), ACCOUNTS, NOW)


def test_transfer_defaults_target_amount_and_currency():
    entry = build_entry(
        _data(kind="transfer", amount=500000, currency="UZS", account="***1111",
              to_account="Cash UZS", category=None),
        ACCOUNTS,
        NOW,
    )

    assert (entry.to_account, entry.to_amount, entry.to_currency) == ("Cash UZS", 500000, "UZS")
    assert entry.category == "Transfer"


def test_transfer_to_same_account_is_rejected():
    with pytest.raises(AIEntryError):
        build_entry(_data(kind="transfer", currency="UZS", account="Cash UZS", to_account="Cash UZS"), ACCOUNTS, NOW)


def test_exchange_needs_both_sides_in_different_currencies():
    entry = build_entry(
        _data(kind="exchange", amount=100, currency="USD", account="Cash USD",
              to_account="Cash UZS", to_amount=1207000, to_currency="UZS", category=None),
        ACCOUNTS,
        NOW,
    )

    assert entry.category == "Exchange"
    assert entry.to_amount == 1207000

    with pytest.raises(AIEntryError):
        build_entry(_data(kind="exchange", to_account="Cash UZS", to_amount=None, to_currency="UZS"), ACCOUNTS, NOW)
    with pytest.raises(AIEntryError):
        build_entry(_data(kind="exchange", to_account="Cash UZS", to_amount=20, to_currency="USD"), ACCOUNTS, NOW)


def test_description_is_truncated():
    entry = build_entry(_data(description="x" * 500), ACCOUNTS, NOW)

    assert len(entry.description) == ai_entry.MAX_DESCRIPTION_LENGTH


def test_missing_field_is_rejected():
    data = _data()
    del data["currency"]

    with pytest.raises(AIEntryError):
        build_entry(data, ACCOUNTS, NOW)


# ---------------------------------------------------------------------------
# parse_text (OpenRouter call, mocked)
# ---------------------------------------------------------------------------

def _client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_parse_text_sends_schema_and_returns_entry():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers["Authorization"]
        reply = {"choices": [{"message": {"content": json.dumps(_data())}}]}
        return httpx.Response(200, json=reply)

    entry = asyncio.run(parse_text("spent 20$ cash on dinner", ACCOUNTS, NOW,
                                   api_key="k", model="m", client=_client(handler)))

    assert entry.amount == 20
    assert seen["auth"] == "Bearer k"
    assert seen["body"]["model"] == "m"
    assert seen["body"]["response_format"]["type"] == "json_schema"
    assert seen["body"]["messages"][-1] == {"role": "user", "content": "spent 20$ cash on dinner"}
    # The prompt tells the model which accounts and categories exist.
    system = seen["body"]["messages"][0]["content"]
    assert "Cash USD" in system and "Food & Cafes" in system and "2026-12-02 21:00" in system


def test_parse_text_http_error_raises_entry_error():
    with pytest.raises(AIEntryError, match="^Could not read that right now. Try again in a minute$"):
        asyncio.run(parse_text("x", ACCOUNTS, NOW, api_key="k", model="m",
                               client=_client(lambda r: httpx.Response(401, json={"error": {}}))))


def test_parse_text_invalid_json_raises_entry_error():
    reply = {"choices": [{"message": {"content": "not json"}}]}

    with pytest.raises(AIEntryError, match="^I did not understand. Try: spent 20k on taxi$"):
        asyncio.run(parse_text("x", ACCOUNTS, NOW, api_key="k", model="m",
                               client=_client(lambda r: httpx.Response(200, json=reply))))


def test_parse_text_retries_once_on_empty_content():
    replies = [
        {"choices": [{"message": {"content": None}}]},
        {"choices": [{"message": {"content": json.dumps(_data())}}]},
    ]

    entry = asyncio.run(parse_text("x", ACCOUNTS, NOW, api_key="k", model="m",
                                   client=_client(lambda r: httpx.Response(200, json=replies.pop(0)))))

    assert entry.amount == 20


def test_parse_text_empty_content_twice_asks_to_try_again():
    empty = {"choices": [{"message": {"content": None}}]}

    with pytest.raises(AIEntryError, match="try again"):
        asyncio.run(parse_text("x", ACCOUNTS, NOW, api_key="k", model="m",
                               client=_client(lambda r: httpx.Response(200, json=empty))))


def test_parse_text_without_api_key_raises_entry_error():
    with pytest.raises(AIEntryError, match="^Typed entries are switched off on the server$"):
        asyncio.run(parse_text("x", ACCOUNTS, NOW, api_key="", model="m"))


# ---------------------------------------------------------------------------
# Error sentences shown to the user: short, plain, no jargon
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("overrides, message", [
    ({"kind": "unknown"}, "That is not about money. Try: spent 20k on taxi"),
    ({"kind": "bogus"}, "I did not understand. Try: spent 20k on taxi"),
    ({"amount": 0}, "The amount must be more than zero"),
    ({"account": "Wallet"}, "I do not know the account Wallet"),
    ({"kind": "transfer", "to_account": None}, "Say which other account the money went to"),
    ({"kind": "exchange", "to_account": "Cash UZS"}, "Say how much you got and in which currency"),
    ({"kind": "exchange", "to_account": "Cash UZS", "to_amount": 5, "to_currency": "USD"},
     "An exchange needs two different currencies"),
    ({"timestamp": "yesterday"}, "I could not read the date yesterday"),
    ({"timestamp": "2027-01-01 10:00"}, "The date 2027-01-01 10:00 is in the future"),
])
def test_error_sentences(overrides, message):
    with pytest.raises(AIEntryError) as caught:
        build_entry(_data(**overrides), ACCOUNTS, NOW)

    assert str(caught.value) == message
