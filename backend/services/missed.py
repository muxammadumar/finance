"""Find card transactions whose bot message never went out.

The scraper and the SMS route ask the bot to announce each new card
transaction once, right after saving it, and give up if the backend or
Telegram is down at that moment. The transaction is then saved but the user
never gets the message with category buttons. backend/jobs.py re-sends those.

A transaction counts as missed only while it is between two minutes and two
days old (``created_at``, UTC): younger ones may still be announced by the
normal path, which runs milliseconds after the insert, and older ones are
history (a first scraper run can import months of it) that must not be
announced.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List

from backend.db.session import get_db

MIN_AGE = timedelta(minutes=2)
MAX_AGE = timedelta(hours=48)
DEFAULT_LIMIT = 10
# created_at is SQLite's datetime('now'): UTC, 'YYYY-MM-DD HH:MM:SS'.
_CREATED_AT_FORMAT = "%Y-%m-%d %H:%M:%S"


def _utc_text(moment: datetime) -> str:
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc)
    return moment.strftime(_CREATED_AT_FORMAT)


async def find_missed(now: datetime, limit: int = DEFAULT_LIMIT) -> List[int]:
    """Ids of card transactions still waiting for their bot message, oldest first.

    *now* may be aware (any zone) or naive UTC.
    """
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT t.id FROM transactions t "
            "WHERE t.card LIKE '***%' AND t.category IS NULL "
            "AND COALESCE(t.kind, '') = '' AND t.linked_tx_id IS NULL "
            "AND t.created_at >= ? AND t.created_at <= ? "
            "AND NOT EXISTS (SELECT 1 FROM bot_messages m WHERE m.transaction_id = t.id) "
            "ORDER BY t.created_at, t.id LIMIT ?",
            (_utc_text(now - MAX_AGE), _utc_text(now - MIN_AGE), limit),
        )
        rows = await cursor.fetchall()
    return [row["id"] for row in rows]
