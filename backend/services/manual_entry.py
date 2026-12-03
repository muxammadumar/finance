"""Save an entry the user typed (parsed by ai_entry) without double-counting.

Card transactions always arrive from bank alerts, so a card is never written
from typed text: its side of the entry is matched to the bank transaction
already stored (closest in time within a day). Only cash sides are inserted.

- expense / income on a card: sets the category of the bank transaction.
- expense / income in cash: inserts one row.
- transfer / exchange: each side is matched (card) or inserted (cash), and
  the two are linked with ``kind`` = 'transfer' or 'exchange', so analytics
  skip them.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from backend.bot.fmt import money
from backend.db.models import to_tiyin
from backend.db.session import get_db
from backend.services import debts
from backend.services import transactions as svc
from backend.services.accounts import is_card
from backend.services.reports import currency_of
from backend.services.ai_entry import TIMESTAMP_FORMAT, Entry

logger = logging.getLogger(__name__)

# A bank alert can arrive before or after the user types the entry, and the
# user may log something from earlier in the day.
BANK_MATCH_WINDOW = timedelta(hours=24)


class EntrySaveError(Exception):
    """The entry can't be saved; message is user-facing."""


async def save_entry(entry: Entry) -> List[Dict[str, Any]]:
    """Save *entry*; returns the transactions it created or updated.

    A ``debt`` entry moves no money, so it creates no transaction: it is only
    recorded in the per-person ledger and the result is empty.
    """
    if entry.kind == "debt":
        await debts.add_iou(
            entry.person, entry.direction, entry.amount, entry.currency,
            entry.description or None, entry.timestamp,
        )
        logger.info("[entry] saved debt with %s", entry.person)
        return []

    async with get_db() as db:
        if entry.kind in ("expense", "income"):
            tx_type = "debit" if entry.kind == "expense" else "credit"
            tx_id = await _side(db, entry, tx_type, entry.account, entry.amount, entry.currency)
            await db.execute(
                "UPDATE transactions SET category = ? WHERE id = ?", (entry.category, tx_id)
            )
            debt_type = debts.DEBT_TYPE_BY_CATEGORY.get(entry.category)
            if entry.person and debt_type:
                await debts.add_entry(
                    db, entry.person, debts.signed_amount(debt_type, to_tiyin(entry.amount)),
                    entry.currency, entry.description or None, entry.timestamp, tx_id,
                )
            ids = [tx_id]
        else:
            source = await _side(db, entry, "debit", entry.account, entry.amount, entry.currency)
            target = await _side(
                db, entry, "credit", entry.to_account, entry.to_amount, entry.to_currency
            )
            for this_id, other_id in ((source, target), (target, source)):
                await db.execute(
                    "UPDATE transactions SET kind = ?, linked_tx_id = ?, category = ? WHERE id = ?",
                    (entry.kind, other_id, entry.category, this_id),
                )
            ids = [source, target]
        # Nothing is committed if any side fails above: no half-saved entries.
        await db.commit()

    logger.info("[entry] saved %s as tx %s", entry.kind, ids)
    return [await svc.get_transaction(tx_id) for tx_id in ids]


ADJUSTMENT_KIND = "adjustment"
ADJUSTMENT_CATEGORY = "Balance adjustment"


async def set_cash_balance(account: str, amount: float, timestamp: str) -> None:
    """Make a cash account show *amount* by recording the difference.

    The difference is a ``kind = 'adjustment'`` row, so it moves the cash
    balance without counting as income or spending. Cards can't be set:
    their balance is what the bank reports.
    """
    if is_card(account):
        raise EntrySaveError("Card balances come from the bank and cannot be set by hand")
    currency = currency_of(account)
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT COALESCE(SUM(CASE WHEN type = 'credit' THEN amount ELSE -amount END), 0) AS net "
            "FROM transactions WHERE card = ? AND currency = ?",
            (account, currency),
        )
        current = (await cursor.fetchone())["net"]
        difference = to_tiyin(amount) - current
        if difference == 0:
            return
        await db.execute(
            "INSERT INTO transactions (type, description, amount, currency, card, merchant, "
            "timestamp, raw_message, kind, category) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "credit" if difference > 0 else "debit",
                "Manual: balance set",
                abs(difference),
                currency,
                account,
                "Balance set to {:,.2f} {}".format(amount, currency),
                timestamp,
                "Balance of %s set to %.2f %s" % (account, amount, currency),
                ADJUSTMENT_KIND,
                ADJUSTMENT_CATEGORY,
            ),
        )
        await db.commit()
    logger.info("[balance] %s set to %.2f %s", account, amount, currency)


async def _side(db, entry: Entry, tx_type: str, account: str, amount: float, currency: str) -> int:
    """Return the id for one side: the matched bank row (card) or a new row (cash)."""
    if not is_card(account):
        return await _insert(db, entry, tx_type, account, amount, currency)

    bank = await _find_bank_transaction(db, account, tx_type, amount, currency, entry.timestamp)
    if bank is None:
        # Card payments come in from the bank by themselves; a typed one only
        # labels the bank's row, found within BANK_MATCH_WINDOW.
        raise EntrySaveError(
            "The bank has not reported %s on %s yet. Send this again once it has"
            % (money(amount, currency), account)
        )
    return bank["id"]


async def _find_bank_transaction(
    db, account: str, tx_type: str, amount: float, currency: str, timestamp: str
) -> Optional[Dict[str, Any]]:
    when = datetime.strptime(timestamp, TIMESTAMP_FORMAT)
    cursor = await db.execute(
        "SELECT * FROM transactions "
        "WHERE card = ? AND type = ? AND amount = ? AND currency = ? "
        "AND linked_tx_id IS NULL AND COALESCE(kind, '') = '' "
        "AND timestamp BETWEEN ? AND ? "
        "ORDER BY ABS(julianday(timestamp) - julianday(?)), id LIMIT 1",
        (
            account,
            tx_type,
            to_tiyin(amount),
            currency,
            (when - BANK_MATCH_WINDOW).strftime(TIMESTAMP_FORMAT),
            (when + BANK_MATCH_WINDOW).strftime(TIMESTAMP_FORMAT),
            timestamp,
        ),
    )
    return await cursor.fetchone()


async def _insert(db, entry: Entry, tx_type: str, account: str, amount: float, currency: str) -> int:
    cursor = await db.execute(
        "INSERT INTO transactions "
        "(type, description, amount, currency, card, merchant, timestamp, raw_message) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            tx_type,
            "Manual: %s" % entry.kind,
            to_tiyin(amount),
            currency,
            account,
            entry.description or None,
            entry.timestamp,
            "Typed entry: %s" % entry.model_dump_json(),
        ),
    )
    return cursor.lastrowid
