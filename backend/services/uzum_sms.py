"""Parse and store Uzum Bank Visa SMS alerts.

The Visa card isn't covered by the Telegram notification bots, so its SMS
alerts are forwarded from the phone (iOS Shortcuts) to POST /api/ingest/sms.

Three layouts exist:

- the current two-line English one: a title line ("Purchase", "Withdrawal",
  "Transfer sent", "Card credited", "Cashback credited"), then the body
  ("2 500 UZS, card *1234, SHOP. Available: 68 743,74 UZS"). The line break
  may arrive as "\\n", "\\r\\n" or a single space;
- an older one-line English one ("Purchase, card *1234: ...");
- an older transliterated Russian one ("Spisanie, karta ****1234: ...").

The SMS carries no timestamp, so the arrival time is used.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from typing import Any, Dict, Optional, Tuple
from zoneinfo import ZoneInfo

from backend.db.models import to_tiyin
from backend.db.session import get_db
from backend.services import transactions as svc

logger = logging.getLogger(__name__)

TASHKENT = ZoneInfo("Asia/Tashkent")
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M"  # matches the CardXabar transactions
# SMS and app notification for one payment arrive within seconds of each other.
DUPLICATE_WINDOW = timedelta(minutes=10)

# "2500,00" / "4.99" / "1 250 000,50" / "10 000"
_AMT = r"\d[\d ]*(?:[.,]\d{2})?"
_CUR = r"[A-Za-z]{3}"

# Each pattern yields named groups: desc, card, amount, currency, merchant,
# balance. The formats don't overlap, so order is for readability only.
_PATTERNS = [
    (
        "debit",
        re.compile(
            r"^(?P<desc>Purchase|Withdrawal), card \*(?P<card>\d{4}): "
            r"(?P<amount>%s) (?P<currency>%s), (?P<merchant>.+?)\. "
            r"Available(?: balance)?: (?P<balance>%s) %s$" % (_AMT, _CUR, _AMT, _CUR)
        ),
    ),
    (
        "credit",
        re.compile(
            r"^(?P<desc>Top-up), card \*(?P<card>\d{4}): "
            r"(?P<amount>%s) (?P<currency>%s) from (?P<merchant>.+?)\. "
            r"Available balance: (?P<balance>%s) %s$" % (_AMT, _CUR, _AMT, _CUR)
        ),
    ),
    (
        # Two-line format: "Card credited\n10 000 UZS from X, card *1234. ..."
        "credit",
        re.compile(
            r"^(?P<desc>Card credited)\s+"
            r"(?P<amount>%s) (?P<currency>%s) from (?P<merchant>.+?), card \*(?P<card>\d{4})\. "
            r"Available: (?P<balance>%s) %s$" % (_AMT, _CUR, _AMT, _CUR)
        ),
    ),
    (
        # Two-line format: "Purchase\n2 500 UZS, card *1234, SHOP. Available: ..."
        # (also "Transfer sent" / "Withdrawal"). The merchant may contain dots
        # and commas, so it runs greedily up to the last ". Available:".
        "debit",
        re.compile(
            r"^(?P<desc>Purchase|Withdrawal|Transfer sent)\s+"
            r"(?P<amount>%s) (?P<currency>%s), card \*(?P<card>\d{4}), (?P<merchant>.+)\. "
            r"Available: (?P<balance>%s) %s$" % (_AMT, _CUR, _AMT, _CUR)
        ),
    ),
    (
        # Two-line format: "Cashback credited\n1 700 UZS, card *1234. Available: ..."
        # No merchant in the text; _FIXED_MERCHANTS supplies it.
        "credit",
        re.compile(
            r"^(?P<desc>Cashback credited)\s+"
            r"(?P<amount>%s) (?P<currency>%s), card \*(?P<card>\d{4})\. "
            r"Available: (?P<balance>%s) %s$" % (_AMT, _CUR, _AMT, _CUR)
        ),
    ),
    (
        "credit",
        re.compile(
            r"^(?P<desc>Cashback) top-up from (?P<merchant>Uzum Bank): "
            r"(?P<amount>%s) (?P<currency>%s), Card \*(?P<card>\d{4})\. "
            r"Available balance: (?P<balance>%s) %s$" % (_AMT, _CUR, _AMT, _CUR)
        ),
    ),
    (
        "debit",
        re.compile(
            r"^(?P<desc>Spisanie), karta \*+(?P<card>\d{4}): "
            r"(?P<amount>%s) (?P<currency>%s), (?P<merchant>.+?)\. "
            r"Dostupno: (?P<balance>%s) %s$" % (_AMT, _CUR, _AMT, _CUR)
        ),
    ),
    (
        "credit",
        re.compile(
            r"^(?P<desc>Vozvrat), karta \*+(?P<card>\d{4}): "
            r"(?P<amount>%s) (?P<currency>%s), (?P<merchant>.+?)\. "
            r"Dostupno: (?P<balance>%s) %s$" % (_AMT, _CUR, _AMT, _CUR)
        ),
    ),
    (
        "credit",
        re.compile(
            r"^(?P<desc>Popolnenie) ot (?P<merchant>.+?) na "
            r"(?P<amount>%s) (?P<currency>%s), karta \*+(?P<card>\d{4})\. "
            r"Dostupno: (?P<balance>%s) %s$" % (_AMT, _CUR, _AMT, _CUR)
        ),
    ),
]

# Merchant for formats whose text names none; matches the older
# "Cashback top-up from Uzum Bank" alert so both land on one merchant.
_FIXED_MERCHANTS = {"Cashback credited": "Uzum Bank"}


_SPACE_FOLD = str.maketrans({"\xa0": " ", " ": " ", " ": " "})


def _to_float(amount: str) -> float:
    return float(amount.replace(" ", "").replace(",", "."))


def _normalise_currency(currency: str) -> str:
    upper = currency.upper()
    return "UZS" if upper == "SUM" else upper


def parse_uzum_sms(text: Optional[str], received_at: str) -> Optional[Dict[str, Any]]:
    """Parse one Uzum SMS into the same dict shape as ``scraper.parser``.

    Returns None for anything that isn't a completed transaction: failed
    payments, confirmation codes, card notices, promos.
    """
    if not isinstance(text, str):
        return None
    # Uzum separates thousands with U+00A0 ("10\xa0000"); fold such spaces
    # into plain ones so one amount pattern fits every message.
    stripped = text.translate(_SPACE_FOLD).strip()
    if not stripped:
        return None

    for txn_type, pattern in _PATTERNS:
        match = pattern.match(stripped)
        if match:
            desc = match.group("desc")
            return {
                "type": txn_type,
                "description": desc,
                "amount": _to_float(match.group("amount")),
                "currency": _normalise_currency(match.group("currency")),
                "card": "***" + match.group("card"),
                "merchant": match.groupdict().get("merchant") or _FIXED_MERCHANTS[desc],
                "timestamp": received_at,
                "balance": _to_float(match.group("balance")),
                "raw_message": stripped,
            }
    return None


async def _is_same_payment_recently_saved(db, parsed: Dict[str, Any], now: datetime) -> bool:
    """True if this payment arrived already, e.g. by SMS and app notification.

    The SMS and the notification for one payment can differ in whitespace,
    so match on card + type + amount + balance; the running balance makes a
    genuine repeat payment distinct.
    """
    cutoff = (now - DUPLICATE_WINDOW).strftime(TIMESTAMP_FORMAT)
    cursor = await db.execute(
        "SELECT 1 FROM transactions "
        "WHERE card = ? AND type = ? AND amount = ? AND balance = ? AND timestamp >= ?",
        (
            parsed["card"],
            parsed["type"],
            to_tiyin(parsed["amount"]),
            to_tiyin(parsed["balance"]),
            cutoff,
        ),
    )
    return await cursor.fetchone() is not None


async def ingest_sms(text: str, now: Optional[datetime] = None) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Store an SMS and, if it is a transaction, the parsed transaction.

    Returns ``(status, transaction)`` where status is ``saved``, ``ignored``
    (stored as a raw message only) or ``duplicate`` (identical text already
    stored; the balance in every alert makes real repeats distinct).
    """
    stripped = text.strip()
    now = now or datetime.now(TASHKENT)
    received_at = now.strftime(TIMESTAMP_FORMAT)
    parsed = parse_uzum_sms(stripped, received_at)

    async with get_db() as db:
        cursor = await db.execute(
            "SELECT 1 FROM raw_messages "
            "WHERE telegram_message_id IS NULL AND message_text = ?",
            (stripped,),
        )
        if await cursor.fetchone():
            return "duplicate", None

        if parsed is not None and await _is_same_payment_recently_saved(db, parsed, now):
            logger.info("[sms] same payment already saved (SMS + app notification)")
            return "duplicate", None

        cursor = await db.execute(
            "INSERT INTO raw_messages (message_text) VALUES (?)", (stripped,)
        )
        raw_message_id = cursor.lastrowid

        if parsed is None:
            await db.commit()
            logger.info("[sms] raw message #%d is not a transaction", raw_message_id)
            return "ignored", None

        cursor = await db.execute(
            "INSERT INTO transactions "
            "(type, description, amount, currency, card, merchant, "
            " timestamp, balance, raw_message, raw_message_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                parsed["type"],
                parsed["description"],
                to_tiyin(parsed["amount"]),
                parsed["currency"],
                parsed["card"],
                parsed["merchant"],
                parsed["timestamp"],
                to_tiyin(parsed["balance"]),
                parsed["raw_message"],
                raw_message_id,
            ),
        )
        transaction_id = cursor.lastrowid
        await db.commit()

    logger.info(
        "[sms] %s %.2f %s | %s | tx #%d",
        parsed["type"], parsed["amount"], parsed["currency"], parsed["card"], transaction_id,
    )
    return "saved", await svc.get_transaction(transaction_id)
