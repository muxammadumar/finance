"""Turn a free-text message ("spent 20$ cash on dinner") into an entry.

The text goes to a small model on OpenRouter with a strict JSON schema; the
reply is then validated against the user's accounts and category lists here,
so nothing the model invents reaches the database unchecked.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Literal, Optional
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, ValidationError

from backend.bot.notifications import EXPENSE_CATEGORIES, INCOME_CATEGORIES

logger = logging.getLogger(__name__)

TASHKENT = ZoneInfo("Asia/Tashkent")
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M"
MAX_DESCRIPTION_LENGTH = 200
# A date slightly ahead of "now" is clock skew; further ahead is a misread.
MAX_FUTURE_SKEW = timedelta(days=1)
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
REQUEST_TIMEOUT_SECONDS = 30
MAX_OUTPUT_TOKENS = 400
MAX_ATTEMPTS = 2
CURRENCIES = ("UZS", "USD")


class AIEntryError(Exception):
    """The text could not be turned into a valid entry; message is user-facing."""


class Entry(BaseModel):
    kind: Literal["expense", "income", "transfer", "exchange"]
    amount: float
    currency: str
    account: str
    to_account: Optional[str] = None
    to_amount: Optional[float] = None
    to_currency: Optional[str] = None
    category: str
    description: str = ""
    timestamp: str


class _ModelReply(BaseModel):
    """Shape of the model's JSON before the business rules are applied."""

    kind: Literal["expense", "income", "transfer", "exchange", "unknown"]
    amount: float
    currency: Literal["UZS", "USD"]
    account: str
    to_account: Optional[str]
    to_amount: Optional[float]
    to_currency: Optional[Literal["UZS", "USD"]]
    category: Optional[str]
    description: Optional[str]
    timestamp: Optional[str]


def _nullable(json_type: str, **extra: Any) -> Dict[str, Any]:
    return {"type": [json_type, "null"], **extra}


def _response_schema(accounts: Dict[str, str]) -> Dict[str, Any]:
    names = list(accounts)
    properties = {
        "kind": {"type": "string", "enum": ["expense", "income", "transfer", "exchange", "unknown"]},
        "amount": {"type": "number"},
        "currency": {"type": "string", "enum": list(CURRENCIES)},
        "account": {"type": "string", "enum": names},
        "to_account": _nullable("string"),
        "to_amount": _nullable("number"),
        "to_currency": _nullable("string"),
        "category": _nullable("string"),
        "description": _nullable("string"),
        "timestamp": _nullable("string"),
    }
    return {
        "name": "money_entry",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "required": list(properties),
            "properties": properties,
        },
    }


def _system_prompt(accounts: Dict[str, str], now: datetime) -> str:
    account_lines = "\n".join("- %s: %s" % (name, label) for name, label in accounts.items())
    return (
        "You turn one message about the user's money into one JSON record. The "
        "message may be in English, Russian or Uzbek.\n\n"
        "Now (Asia/Tashkent): %(now)s.\n\n"
        "Accounts (use the name before the colon):\n%(accounts)s\n\n"
        "kind:\n"
        "- expense: money spent or lent. income: money received, borrowed or paid back to the user.\n"
        "- transfer: between two of the user's accounts in one currency (e.g. ATM withdrawal: card -> Cash UZS).\n"
        "- exchange: one currency for another (e.g. 100$ to sum); fill to_account, to_amount, to_currency.\n"
        "- unknown: the message is not a money record.\n\n"
        "Amounts: 'k'/'ming' = thousand, 'm'/'mln'/'million' = million. "
        "'sum', \"so'm\", 'сум' = UZS; '$', 'dollar', 'доллар' = USD. "
        "Without an account, cash in the stated currency is meant (Cash UZS / Cash USD).\n\n"
        "category: for expense one of: %(expense)s. For income one of: %(income)s. "
        "Null for transfer and exchange.\n"
        "description: a few words on what it was for, in the user's language.\n"
        "timestamp: 'YYYY-MM-DD HH:MM' if the message names a time or day "
        "(resolve 'yesterday' etc. from now), otherwise null."
    ) % {
        "now": now.strftime(TIMESTAMP_FORMAT),
        "accounts": account_lines,
        "expense": ", ".join(EXPENSE_CATEGORIES),
        "income": ", ".join(INCOME_CATEGORIES),
    }


def _resolve_timestamp(value: Optional[str], now: datetime) -> str:
    if not value:
        return now.strftime(TIMESTAMP_FORMAT)
    try:
        when = datetime.strptime(value, TIMESTAMP_FORMAT).replace(tzinfo=now.tzinfo)
    except ValueError:
        raise AIEntryError("Couldn't read the date %r." % value)
    if when > now + MAX_FUTURE_SKEW:
        raise AIEntryError("The date %s is in the future." % value)
    return value


def _category(kind: str, category: Optional[str]) -> str:
    if kind == "transfer":
        return "Transfer"
    if kind == "exchange":
        return "Exchange"
    allowed = INCOME_CATEGORIES if kind == "income" else EXPENSE_CATEGORIES
    return category if category in allowed else "Other"


def build_entry(data: Dict[str, Any], accounts: Dict[str, str], now: datetime) -> Entry:
    """Validate the model's JSON against the schema and the business rules."""
    try:
        reply = _ModelReply(**data)
    except ValidationError:
        raise AIEntryError("Couldn't understand that as a money record.")

    if reply.kind == "unknown":
        raise AIEntryError("That doesn't look like a money record.")
    if reply.amount <= 0:
        raise AIEntryError("The amount must be positive.")
    if reply.account not in accounts:
        raise AIEntryError("Unknown account %r." % reply.account)

    to_account, to_amount, to_currency = None, None, None
    if reply.kind in ("transfer", "exchange"):
        to_account = reply.to_account
        if to_account not in accounts or to_account == reply.account:
            raise AIEntryError("Need a second, different account to move the money to.")
        to_amount = reply.to_amount if reply.to_amount is not None else (
            reply.amount if reply.kind == "transfer" else None
        )
        to_currency = reply.to_currency or (reply.currency if reply.kind == "transfer" else None)
        if to_amount is None or to_amount <= 0 or to_currency is None:
            raise AIEntryError("For an exchange, say how much you got and in which currency.")
        if reply.kind == "exchange" and to_currency == reply.currency:
            raise AIEntryError("An exchange needs two different currencies.")

    return Entry(
        kind=reply.kind,
        amount=reply.amount,
        currency=reply.currency,
        account=reply.account,
        to_account=to_account,
        to_amount=to_amount,
        to_currency=to_currency,
        category=_category(reply.kind, reply.category),
        description=(reply.description or "")[:MAX_DESCRIPTION_LENGTH],
        timestamp=_resolve_timestamp(reply.timestamp, now),
    )


async def parse_text(
    text: str,
    accounts: Dict[str, str],
    now: datetime,
    api_key: str,
    model: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Entry:
    """Ask the model to read *text*, then validate its answer."""
    if not api_key:
        raise AIEntryError("AI is not configured (OPENROUTER_API_KEY missing).")

    body = {
        "model": model,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "messages": [
            {"role": "system", "content": _system_prompt(accounts, now)},
            {"role": "user", "content": text},
        ],
        "response_format": {"type": "json_schema", "json_schema": _response_schema(accounts)},
    }
    owns_client = client is None
    client = client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS)
    try:
        content = None
        # OpenRouter now and then returns an empty message; the same request
        # succeeds on a second try.
        for _ in range(MAX_ATTEMPTS):
            response = await client.post(
                OPENROUTER_URL, json=body, headers={"Authorization": "Bearer %s" % api_key}
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            if content:
                break
        if not content:
            raise AIEntryError("The AI gave an empty answer, please try again.")
        data = json.loads(content)
    except httpx.HTTPError as exc:
        logger.error("OpenRouter request failed: %s", exc)
        raise AIEntryError("The AI service is unavailable right now, try again later.")
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        logger.error("Unexpected OpenRouter reply: %s", exc)
        raise AIEntryError("Couldn't understand that as a money record.")
    finally:
        if owns_client:
            await client.aclose()

    if not isinstance(data, dict):
        raise AIEntryError("Couldn't understand that as a money record.")
    return build_entry(data, accounts, now)


def describe_entry(entry: Entry, accounts: Dict[str, str]) -> str:
    """Human-readable summary shown before the user confirms."""

    def money(amount: float, currency: str) -> str:
        return "{:,.2f} {}".format(amount, currency)

    def name(account: Optional[str]) -> str:
        label = accounts.get(account or "", "")
        return "%s (%s)" % (account, label) if label and label != account else str(account)

    if entry.kind == "expense":
        head = "➖ Expense: %s from %s" % (money(entry.amount, entry.currency), name(entry.account))
    elif entry.kind == "income":
        head = "➕ Income: %s to %s" % (money(entry.amount, entry.currency), name(entry.account))
    elif entry.kind == "transfer":
        head = "↔️ Transfer: %s %s → %s" % (
            money(entry.amount, entry.currency), name(entry.account), name(entry.to_account))
    else:
        rate = (entry.amount / entry.to_amount) if entry.currency == "UZS" else (entry.to_amount / entry.amount)
        head = "\U0001f4b1 Exchange: %s (%s) → %s (%s), rate {:,.2f}".format(rate) % (
            money(entry.amount, entry.currency), name(entry.account),
            money(entry.to_amount, entry.to_currency), name(entry.to_account))

    lines = [head, "\U0001f3f7 %s" % entry.category]
    if entry.description:
        lines.append("\U0001f4dd %s" % entry.description)
    lines.append("\U0001f553 %s" % entry.timestamp)
    return "\n".join(lines)
