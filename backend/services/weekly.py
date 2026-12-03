"""Numbers behind the weekly summary (the bot's /week and the Sunday message).

Counted like the monthly report (backend/services/reports.py): transfers,
exchanges, adjustments, loans and repayments are left out, and of a split
payment only the user's share is spending. The summary is about sum; dollar
spending is only given as its own total, never added in.

Weeks run Monday to Sunday and are selected by a range on ``timestamp``
(Tashkent time, ``YYYY-MM-DD HH:MM``), because a week can span two months.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, Optional, Tuple

from backend.db.models import from_tiyin
from backend.db.session import get_db
from backend.services.debts import DEBT_CATEGORIES
from backend.services.reports import UNCATEGORIZED
from backend.services.transactions import COUNTED_ONLY

CURRENCY = "UZS"
SECOND_CURRENCY = "USD"
DAYS_IN_WEEK = 7
TOP_CATEGORIES = 3

# Spending rows: debits that are counted and are not debt movements.
_SPENDING = (
    "type = 'debit' AND currency = ? AND timestamp >= ? AND timestamp < ? "
    "AND " + COUNTED_ONLY + " AND COALESCE(category, '') NOT IN (?, ?, ?, ?)"
)
_OWN_PART = "amount - COALESCE(shared_amount, 0)"


def week_bounds(day: date) -> Tuple[date, date]:
    """The Monday and the Sunday of the week containing *day*."""
    monday = day - timedelta(days=day.weekday())
    return monday, monday + timedelta(days=DAYS_IN_WEEK - 1)


def _range(start: date, days: int) -> Tuple[str, str]:
    """``timestamp`` bounds for *days* days from *start*: [start 00:00, end)."""
    return start.isoformat() + " 00:00", (start + timedelta(days=days)).isoformat() + " 00:00"


async def week_report(start: date, days: int = DAYS_IN_WEEK) -> Dict[str, Any]:
    """Summary of the first *days* days of the week that begins on Monday *start*.

    With fewer than seven days (a week still running) the previous week
    counts only as many days, so three days are not set against seven.
    ``previous_spending`` is None when there is no data from before *start*.
    """
    since, until = _range(start, days)
    prev_since, prev_until = _range(start - timedelta(days=DAYS_IN_WEEK), days)
    debt = tuple(DEBT_CATEGORIES.values())
    async with get_db() as db:
        spending = await _spending(db, CURRENCY, since, until, debt)
        usd = await _spending(db, SECOND_CURRENCY, since, until, debt)
        has_earlier = await _has_data_before(db, since)
        previous = await _spending(db, CURRENCY, prev_since, prev_until, debt) if has_earlier else None
        income = await _income(db, since, until, debt)
        top = await _top_categories(db, since, until, debt)
        largest = await _largest(db, since, until, debt)
        uncategorized = await _uncategorized(db, since, until)
    return {
        "start": start.isoformat(),
        "end": (start + timedelta(days=days - 1)).isoformat(),
        "days": days,
        "spending": spending,
        "previous_spending": previous,
        "income": income,
        "top_categories": top,
        "largest": largest,
        "uncategorized": uncategorized,
        "usd_spending": usd,
    }


async def _spending(db, currency: str, since: str, until: str, debt: Tuple[str, ...]) -> float:
    cursor = await db.execute(
        "SELECT COALESCE(SUM(" + _OWN_PART + "), 0) AS total FROM transactions WHERE " + _SPENDING,
        (currency, since, until, *debt),
    )
    return from_tiyin((await cursor.fetchone())["total"])


async def _income(db, since: str, until: str, debt: Tuple[str, ...]) -> float:
    cursor = await db.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM transactions "
        "WHERE type = 'credit' AND currency = ? AND timestamp >= ? AND timestamp < ? "
        "AND " + COUNTED_ONLY + " AND COALESCE(category, '') NOT IN (?, ?, ?, ?)",
        (CURRENCY, since, until, *debt),
    )
    return from_tiyin((await cursor.fetchone())["total"])


async def _has_data_before(db, since: str) -> bool:
    cursor = await db.execute("SELECT 1 FROM transactions WHERE timestamp < ? LIMIT 1", (since,))
    return (await cursor.fetchone()) is not None


async def _top_categories(db, since: str, until: str, debt: Tuple[str, ...]):
    cursor = await db.execute(
        "SELECT COALESCE(category, ?) AS category, SUM(" + _OWN_PART + ") AS total "
        "FROM transactions WHERE " + _SPENDING + " "
        "GROUP BY 1 HAVING total > 0 ORDER BY total DESC, category LIMIT ?",
        (UNCATEGORIZED, CURRENCY, since, until, *debt, TOP_CATEGORIES),
    )
    return [(row["category"], from_tiyin(row["total"])) for row in await cursor.fetchall()]


async def _largest(db, since: str, until: str, debt: Tuple[str, ...]) -> Optional[Dict[str, Any]]:
    cursor = await db.execute(
        "SELECT COALESCE(NULLIF(merchant, ''), description) AS name, " + _OWN_PART + " AS total, "
        "substr(timestamp, 1, 10) AS day FROM transactions WHERE " + _SPENDING + " "
        "AND " + _OWN_PART + " > 0 ORDER BY total DESC, timestamp, id LIMIT 1",
        (CURRENCY, since, until, *debt),
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    return {"name": row["name"], "amount": from_tiyin(row["total"]), "date": row["day"]}


async def _uncategorized(db, since: str, until: str) -> int:
    """Transactions of the week still without a category (what /uncategorized lists)."""
    cursor = await db.execute(
        "SELECT COUNT(*) AS n FROM transactions WHERE category IS NULL AND timestamp >= ? AND timestamp < ?",
        (since, until),
    )
    return (await cursor.fetchone())["n"]
