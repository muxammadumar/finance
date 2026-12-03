"""Turn a free-text message ("spent 20$ cash on dinner") into an entry.

The text goes to a small model on OpenRouter with a strict JSON schema; the
reply is then validated against the user's accounts and category lists here,
so nothing the model invents reaches the database unchecked.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Literal, Optional, Tuple
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, ValidationError

from backend.bot.fmt import esc, money, number, when
from backend.bot.notifications import EXPENSE_CATEGORIES, INCOME_CATEGORIES
from backend.services.debts import DEBT_TX_TYPE, DEBT_TYPE_BY_CATEGORY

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


NOT_UNDERSTOOD = "I did not understand. Try: spent 20k on taxi"


class Entry(BaseModel):
    # "debt": someone owes someone, no money moves now (no transaction).
    kind: Literal["expense", "income", "transfer", "exchange", "debt"]
    amount: float
    currency: str
    account: str
    to_account: Optional[str] = None
    to_amount: Optional[float] = None
    to_currency: Optional[str] = None
    category: str
    description: str = ""
    timestamp: str
    # The other person, for debts and for expense/income in debt categories.
    person: Optional[str] = None
    direction: Optional[Literal["owes_me", "i_owe"]] = None


class _ModelReply(BaseModel):
    """Shape of the model's JSON before the business rules are applied."""

    kind: Literal["expense", "income", "transfer", "exchange", "debt", "unknown"]
    amount: float
    currency: Literal["UZS", "USD"]
    account: str
    to_account: Optional[str]
    to_amount: Optional[float]
    to_currency: Optional[Literal["UZS", "USD"]]
    category: Optional[str]
    description: Optional[str]
    timestamp: Optional[str]
    person: Optional[str] = None
    direction: Optional[Literal["owes_me", "i_owe"]] = None


class ReplyAction(BaseModel):
    """What a reply to a transaction message asks for, after validation."""

    action: Literal["split", "debt"]
    # split: (person, amount) each of them owes the user.
    shares: List[Tuple[str, float]] = []
    # debt: the transaction itself is a loan or repayment with this person.
    person: Optional[str] = None
    debt_type: Optional[Literal["lent", "returned", "borrowed", "repaid"]] = None


class _Share(BaseModel):
    person: str
    amount: float


class _ModelReplyAction(BaseModel):
    action: Literal["split", "debt", "unknown"]
    people: List[str] = []
    include_me: bool = True
    shares: Optional[List[_Share]] = None
    person: Optional[str] = None
    debt_type: Optional[Literal["lent", "returned", "borrowed", "repaid"]] = None


def _nullable(json_type: str, **extra: Any) -> Dict[str, Any]:
    return {"type": [json_type, "null"], **extra}


def _response_schema(accounts: Dict[str, str]) -> Dict[str, Any]:
    names = list(accounts)
    properties = {
        "kind": {"type": "string", "enum": ["expense", "income", "transfer", "exchange", "debt", "unknown"]},
        "amount": {"type": "number"},
        "currency": {"type": "string", "enum": list(CURRENCIES)},
        "account": {"type": "string", "enum": names},
        "to_account": _nullable("string"),
        "to_amount": _nullable("number"),
        "to_currency": _nullable("string"),
        "category": _nullable("string"),
        "description": _nullable("string"),
        "timestamp": _nullable("string"),
        "person": _nullable("string"),
        "direction": _nullable("string"),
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
        "- debt: someone owes the user or the user owes someone, and no money moves now "
        "(e.g. 'Javohir owes me 100k', 'I owe Temur 50k'); set person and direction "
        "('owes_me' or 'i_owe').\n"
        "- unknown: the message is not a money record.\n\n"
        "person: the other person's name when the message is about lending, borrowing, a debt "
        "or a repayment (also for expense/income in the categories Lent money, Debt returned, "
        "Borrowed money, Debt repayment); otherwise null. direction: only for kind debt.\n\n"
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
        raise AIEntryError("I could not read the date %s" % value)
    if when > now + MAX_FUTURE_SKEW:
        raise AIEntryError("The date %s is in the future" % value)
    return value


def _category(kind: str, category: Optional[str]) -> str:
    if kind == "transfer":
        return "Transfer"
    if kind == "exchange":
        return "Exchange"
    if kind == "debt":
        return "Debt"
    allowed = INCOME_CATEGORIES if kind == "income" else EXPENSE_CATEGORIES
    return category if category in allowed else "Other"


def build_entry(data: Dict[str, Any], accounts: Dict[str, str], now: datetime) -> Entry:
    """Validate the model's JSON against the schema and the business rules."""
    try:
        reply = _ModelReply(**data)
    except ValidationError:
        raise AIEntryError(NOT_UNDERSTOOD)

    if reply.kind == "unknown":
        raise AIEntryError("That is not about money. Try: spent 20k on taxi")
    if reply.amount <= 0:
        raise AIEntryError("The amount must be more than zero")
    if reply.account not in accounts:
        raise AIEntryError("I do not know the account %s" % reply.account)

    to_account, to_amount, to_currency = None, None, None
    if reply.kind in ("transfer", "exchange"):
        to_account = reply.to_account
        if to_account not in accounts or to_account == reply.account:
            raise AIEntryError("Say which other account the money went to")
        to_amount = reply.to_amount if reply.to_amount is not None else (
            reply.amount if reply.kind == "transfer" else None
        )
        to_currency = reply.to_currency or (reply.currency if reply.kind == "transfer" else None)
        if to_amount is None or to_amount <= 0 or to_currency is None:
            raise AIEntryError("Say how much you got and in which currency")
        if reply.kind == "exchange" and to_currency == reply.currency:
            raise AIEntryError("An exchange needs two different currencies")

    category = _category(reply.kind, reply.category)
    person = " ".join((reply.person or "").split()) or None
    direction = None
    if reply.kind == "debt":
        if not person or reply.direction is None:
            raise AIEntryError("Say who owes whom, like: Ali owes me 100k")
        direction = reply.direction
    elif category not in DEBT_TYPE_BY_CATEGORY:
        person = None

    return Entry(
        kind=reply.kind,
        amount=reply.amount,
        currency=reply.currency,
        account=reply.account,
        to_account=to_account,
        to_amount=to_amount,
        to_currency=to_currency,
        category=category,
        description=(reply.description or "")[:MAX_DESCRIPTION_LENGTH],
        timestamp=_resolve_timestamp(reply.timestamp, now),
        person=person,
        direction=direction,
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
    data = await _ask_model(
        _system_prompt(accounts, now), text, _response_schema(accounts), api_key, model, client
    )
    return build_entry(data, accounts, now)


async def _ask_model(
    system: str,
    text: str,
    schema: Dict[str, Any],
    api_key: str,
    model: str,
    client: Optional[httpx.AsyncClient],
) -> Dict[str, Any]:
    """One structured-output call to OpenRouter; returns the parsed JSON object."""
    if not api_key:
        raise AIEntryError("Typed entries are switched off on the server")

    body = {
        "model": model,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": text},
        ],
        "response_format": {"type": "json_schema", "json_schema": schema},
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
            raise AIEntryError("No answer came back. Please try again")
        data = json.loads(content)
    except httpx.HTTPError as exc:
        logger.error("OpenRouter request failed: %s", exc)
        raise AIEntryError("Could not read that right now. Try again in a minute")
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        logger.error("Unexpected OpenRouter reply: %s", exc)
        raise AIEntryError(NOT_UNDERSTOOD)
    finally:
        if owns_client:
            await client.aclose()

    if not isinstance(data, dict):
        raise AIEntryError(NOT_UNDERSTOOD)
    return data


# ---------------------------------------------------------------------------
# Replies to a transaction message: split it, or mark it as a loan/repayment
# ---------------------------------------------------------------------------

def _reply_schema() -> Dict[str, Any]:
    properties = {
        "action": {"type": "string", "enum": ["split", "debt", "unknown"]},
        "people": {"type": "array", "items": {"type": "string"}},
        "include_me": {"type": "boolean"},
        "shares": {
            "type": ["array", "null"],
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["person", "amount"],
                "properties": {"person": {"type": "string"}, "amount": {"type": "number"}},
            },
        },
        "person": _nullable("string"),
        "debt_type": _nullable("string"),
    }
    return {
        "name": "transaction_reply",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "required": list(properties),
            "properties": properties,
        },
    }


def _reply_prompt(tx: Dict[str, Any]) -> str:
    direction = "paid" if tx["type"] == "debit" else "received"
    return (
        "The user replies to one of their bank transactions with an instruction. The message "
        "may be in English, Russian or Uzbek.\n\n"
        "Transaction: the user %(direction)s %(amount)s %(currency)s, %(merchant)s, at %(when)s.\n\n"
        "action:\n"
        "- split: the user paid for several people and others owe their share. people: the "
        "other people's names (not the user). include_me: false only if the user says they "
        "took no part. shares: only if the message gives amounts per person "
        "('k' = thousand), otherwise null for an equal split.\n"
        "- debt: the transaction itself was a loan or a repayment with one person. person: "
        "their name. debt_type: 'lent' (user gave a loan), 'repaid' (user paid back a debt), "
        "'returned' (person paid the user back), 'borrowed' (user received a loan).\n"
        "- unknown: anything else."
    ) % {
        "direction": direction,
        "amount": "{:,.2f}".format(tx["amount"]),
        "currency": tx["currency"],
        "merchant": tx.get("merchant") or "unknown merchant",
        "when": tx["timestamp"],
    }


def _clean_name(name: str) -> str:
    return " ".join((name or "").split())


def build_reply(data: Dict[str, Any], tx: Dict[str, Any]) -> ReplyAction:
    """Validate the model's reply action against the transaction."""
    try:
        reply = _ModelReplyAction(**data)
    except ValidationError:
        raise AIEntryError("I did not understand what to do with this payment")

    if reply.action == "debt":
        person = _clean_name(reply.person or "")
        if not person or reply.debt_type is None:
            raise AIEntryError("Say who it was with, like: Ali paid this back")
        if DEBT_TX_TYPE[reply.debt_type] != tx["type"]:
            raise AIEntryError("That does not fit: this money went %s" % (
                "out" if tx["type"] == "debit" else "in"))
        return ReplyAction(action="debt", person=person, debt_type=reply.debt_type)

    if reply.action != "split":
        raise AIEntryError("Reply like: split with Ali and Temur, or: Ali paid this back")
    if tx["type"] != "debit":
        raise AIEntryError("Only money you paid can be split")
    return ReplyAction(action="split", shares=_split_shares(reply, tx["amount"]))


def _split_shares(reply: "_ModelReplyAction", total: float) -> List[Tuple[str, float]]:
    if reply.shares:
        shares = [(_clean_name(s.person), round(s.amount, 2)) for s in reply.shares]
        if any(not person or amount <= 0 for person, amount in shares):
            raise AIEntryError("Each share needs a name and an amount")
        if sum(amount for _, amount in shares) > total:
            raise AIEntryError("The shares add up to more than the payment")
        return shares

    people = []  # type: List[str]
    for name in (_clean_name(p) for p in reply.people):
        if name and name.lower() not in {p.lower() for p in people}:
            people.append(name)
    if not people:
        raise AIEntryError("Say who to split with, like: split with Ali and Temur")
    parts = len(people) + (1 if reply.include_me else 0)
    # Whole tiyin per share; any remainder stays with the user.
    share = int(round(total * 100)) // parts / 100.0
    return [(person, share) for person in people]


async def parse_reply(
    text: str,
    tx: Dict[str, Any],
    api_key: str,
    model: str,
    client: Optional[httpx.AsyncClient] = None,
) -> ReplyAction:
    data = await _ask_model(_reply_prompt(tx), text, _reply_schema(), api_key, model, client)
    return build_reply(data, tx)


# A typed entry whose time is this close to now was given no time: "now"
# would only repeat what the user already knows.
_JUST_NOW = timedelta(minutes=5)

_DEBT_PHRASES = {
    "lent": "You lent %(person)s %(amount)s",
    "repaid": "You paid %(person)s back %(amount)s",
    "returned": "%(person)s paid you back %(amount)s",
    "borrowed": "You borrowed %(amount)s from %(person)s",
}


def describe_reply(action: ReplyAction, tx: Dict[str, Any]) -> str:
    """The proposal under a reply to a transaction, as HTML."""
    currency = tx["currency"]
    if action.action == "split":
        others = sum(amount for _, amount in action.shares)
        head = "<b>Split %s</b>" % esc(money(tx["amount"], currency))
        if tx.get("merchant"):
            head += " · %s" % esc(tx["merchant"])
        parts = ["%s %s" % (esc(person), number(amount)) for person, amount in action.shares]
        mine = round(tx["amount"] - others, 2)
        if mine > 0:
            parts.append("you %s" % number(mine))
        return "%s\n%s" % (head, " · ".join(parts))

    return _DEBT_PHRASES[action.debt_type] % {
        "person": esc(action.person), "amount": esc(money(tx["amount"], currency)),
    }


def _note_and_time(entry: Entry, now: datetime) -> List[str]:
    """The note and, unless it is about now, the time; both escaped."""
    parts = [esc(entry.description)] if entry.description else []
    try:
        moment = datetime.strptime(entry.timestamp, TIMESTAMP_FORMAT).replace(tzinfo=TASHKENT)
    except ValueError:
        return parts + [esc(entry.timestamp)]
    if abs(now.astimezone(TASHKENT) - moment) > _JUST_NOW:
        parts.append(esc(when(entry.timestamp, now)))
    return parts


def describe_entry(entry: Entry, accounts: Dict[str, str], now: Optional[datetime] = None) -> str:
    """The proposal shown before the user confirms a typed entry, as HTML.

    Account labels ("Uzcard") are shown instead of names when configured.
    """
    now = now or datetime.now(TASHKENT)

    def name(account: Optional[str]) -> str:
        return esc(accounts.get(account or "") or account or "?")

    amount = esc(money(entry.amount, entry.currency))
    details = _note_and_time(entry, now)

    if entry.kind == "debt":
        if entry.direction == "owes_me":
            head = "<b>%s owes you %s</b>" % (esc(entry.person), amount)
        else:
            head = "<b>You owe %s %s</b>" % (esc(entry.person), amount)
        lines = [head]
        if details:
            lines.append(" · ".join(details))
        lines.append("No payment is recorded, only the debt")
        return "\n".join(lines)

    if entry.kind == "exchange":
        rate = (entry.amount / entry.to_amount) if entry.currency == "UZS" else (entry.to_amount / entry.amount)
        head = "<b>Exchange %s → %s</b> · rate %s" % (
            amount, esc(money(entry.to_amount, entry.to_currency)), number(rate))
        second = ["%s → %s" % (name(entry.account), name(entry.to_account))] + details
        return "%s\n%s" % (head, " · ".join(second))

    if entry.kind == "transfer":
        head = "<b>Move %s</b> · %s → %s" % (amount, name(entry.account), name(entry.to_account))
    else:
        verb, preposition = ("Spent", "from") if entry.kind == "expense" else ("Received", "to")
        head = "<b>%s %s</b> %s %s · %s" % (
            verb, amount, preposition, name(entry.account), esc(entry.category))
        if entry.person:
            head += " · %s" % esc(entry.person)
    return "\n".join([head, " · ".join(details)]) if details else head
