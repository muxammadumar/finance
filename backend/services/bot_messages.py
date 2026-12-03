"""Which transaction a bot message is about, so a reply can refer to it.

New messages are remembered by id when sent. For messages sent before this
existed, the transaction is found from the amount and time in their text
(the old "New transaction!" format; such messages are still in the chat).
"""

from __future__ import annotations

import re
from typing import Optional

from backend.db.models import to_tiyin
from backend.db.session import get_db

# "➖ -9,656,000.00 UZS" and "🕓 2026-12-02 16:10" in a notification.
_AMOUNT_RE = re.compile(r"([+-])([\d,]+\.\d{2}) ([A-Z]{3})")
_TIME_RE = re.compile("\U0001f553 (\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2})")


async def remember(chat_id: int, message_id: int, transaction_id: int) -> None:
    async with get_db() as db:
        await db.execute(
            "INSERT OR REPLACE INTO bot_messages (chat_id, message_id, transaction_id) VALUES (?, ?, ?)",
            (chat_id, message_id, transaction_id),
        )
        await db.commit()


async def find_transaction(chat_id: int, message_id: int, text: str) -> Optional[int]:
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT transaction_id FROM bot_messages WHERE chat_id = ? AND message_id = ?",
            (chat_id, message_id),
        )
        row = await cursor.fetchone()
        if row:
            return row["transaction_id"]
        return await _find_by_text(db, text or "")


async def _find_by_text(db, text: str) -> Optional[int]:
    amount, when = _AMOUNT_RE.search(text), _TIME_RE.search(text)
    if not amount or not when:
        return None
    sign, value, currency = amount.groups()
    cursor = await db.execute(
        "SELECT id FROM transactions WHERE type = ? AND amount = ? AND currency = ? AND timestamp = ? "
        "ORDER BY id DESC LIMIT 1",
        (
            "debit" if sign == "-" else "credit",
            to_tiyin(float(value.replace(",", ""))),
            currency,
            when.group(1),
        ),
    )
    row = await cursor.fetchone()
    return row["id"] if row else None
