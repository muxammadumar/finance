"""Regular payments: subscriptions and bills that come back every month.

Conservative on purpose, so the list holds only what clearly repeats. A
merchant counts when, for at least two months in a row ending with the shown
month or the month before it, it was paid exactly once a month, for about the
same amount, on about the same day. Spending is counted as on the Stats tab
(UZS only, no transfers or debt moves, a split payment's own share).
"""

from __future__ import annotations

import calendar
from datetime import date
from statistics import median
from typing import Any, Dict, List, Optional, Tuple

from backend.db.models import from_tiyin
from backend.db.session import get_db
from backend.services.debts import DEBT_CATEGORIES
from backend.services.stats import CURRENCY, shift_month
from backend.services.transactions import COUNTED_ONLY

WINDOW_MONTHS = 4  # calendar months looked at, ending with the shown one
MIN_MONTHS = 2  # in a row
# Highest minus lowest amount at most 15% of their median: with two payments a
# looser "each within 15% of the median" would let 30% apart through.
AMOUNT_TOLERANCE = 0.15
DAY_TOLERANCE = 5  # earliest and latest day of the month at most 5 apart

Month = Tuple[int, int]
Payment = Dict[str, Any]


async def regular_payments(year: int, month: int) -> Dict[str, Any]:
    """{"rows": [...], "monthly_total": x}; rows ordered by the next expected date."""
    by_merchant = await _payments_by_merchant(year, month)
    rows = []
    for merchant, months in by_merchant.items():
        run = _regular_run(months, (year, month))
        if run:
            rows.append(_describe(merchant, run, (year, month)))
    rows.sort(key=lambda row: (row["next_date"], row["merchant"]))
    return {"rows": rows, "monthly_total": round(sum(row["amount"] for row in rows), 2)}


async def _payments_by_merchant(year: int, month: int) -> Dict[str, Dict[Month, List[Payment]]]:
    first = shift_month(year, month, -(WINDOW_MONTHS - 1))
    debt_categories = tuple(DEBT_CATEGORIES.values())
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT merchant, category, timestamp, amount - COALESCE(shared_amount, 0) AS spent "
            "FROM transactions WHERE type = 'debit' AND currency = ? AND timestamp >= ? AND timestamp < ? "
            "AND COALESCE(merchant, '') != '' "
            "AND " + COUNTED_ONLY + " AND COALESCE(category, '') NOT IN (?, ?, ?, ?) "
            "ORDER BY timestamp, id",
            (
                CURRENCY, "%04d-%02d-01" % first, "%04d-%02d-01" % shift_month(year, month, 1),
                *debt_categories,
            ),
        )
        rows = await cursor.fetchall()
    grouped = {}  # type: Dict[str, Dict[Month, List[Payment]]]
    for row in rows:
        if row["spent"] <= 0:
            continue
        stamp = row["timestamp"]
        ym = (int(stamp[:4]), int(stamp[5:7]))
        grouped.setdefault(row["merchant"], {}).setdefault(ym, []).append({
            "category": row["category"],
            "amount": from_tiyin(row["spent"]),
            "date": date(ym[0], ym[1], int(stamp[8:10])),
        })
    return grouped


def _regular_run(months: Dict[Month, List[Payment]], shown: Month) -> Optional[List[Payment]]:
    """The longest steady run of single monthly payments, oldest first, or None."""
    for end in (shown, shift_month(*shown, -1)):
        run = []  # type: List[Payment]
        ym = end
        while len(months.get(ym, [])) == 1 and len(run) < WINDOW_MONTHS:
            run.insert(0, months[ym][0])
            ym = shift_month(*ym, -1)
        # An odd older month should not hide a steady recent run.
        for length in range(len(run), MIN_MONTHS - 1, -1):
            if _steady(run[-length:]):
                return run[-length:]
    return None


def _steady(run: List[Payment]) -> bool:
    amounts = [p["amount"] for p in run]
    days = [p["date"].day for p in run]
    return (
        max(amounts) - min(amounts) <= AMOUNT_TOLERANCE * median(amounts)
        and max(days) - min(days) <= DAY_TOLERANCE
    )


def _describe(merchant: str, run: List[Payment], shown: Month) -> Dict[str, Any]:
    latest = run[-1]
    paid = latest["date"]
    return {
        "merchant": merchant,
        "category": latest["category"],
        "amount": latest["amount"],
        "day": paid.day,
        "next_date": _month_later(paid).isoformat(),
        "paid_this_month": (paid.year, paid.month) == shown,
        "months": len(run),
    }


def _month_later(day: date) -> date:
    year, month = shift_month(day.year, day.month, 1)
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))
