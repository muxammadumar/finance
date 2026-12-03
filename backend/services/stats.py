"""Numbers behind the Mini App's Stats tab (UZS; dollars apart, never converted).

Counted like the monthly report: transfers, exchanges and adjustments are left
out, loans and repayments too, and of a split payment only the user's share is
spending. Months before the first transaction are never shown as zeros.
Dollar spending gets its own small total: it is never added to sum figures,
and the Central Bank rate is used only for net worth.
"""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from backend.db.models import from_tiyin, to_tiyin
from backend.db.session import get_db
from backend.services import reports
from backend.services.debts import DEBT_CATEGORIES
from backend.services.transactions import COUNTED_ONLY

CURRENCY = "UZS"
FLOW_MONTHS = 6
TOP_MERCHANTS = 5
# A projection from fewer days swings too much to be worth showing.
MIN_DAYS_TO_PROJECT = 7

Month = Tuple[int, int]


def shift_month(year: int, month: int, delta: int) -> Month:
    index = year * 12 + month - 1 + delta
    return index // 12, index % 12 + 1


def _label(ym: Month) -> str:
    return "%04d-%02d" % ym


async def first_month() -> Optional[Month]:
    async with get_db() as db:
        cursor = await db.execute("SELECT MIN(timestamp) AS first FROM transactions")
        row = await cursor.fetchone()
    first = row["first"] if row else None
    return (int(first[:4]), int(first[5:7])) if first else None


async def monthly_flows(year: int, month: int) -> List[Dict[str, Any]]:
    """Income, spending, net and savings rate for up to six months ending at *month*."""
    start = await first_month()
    if start is None:
        return []
    flows = []
    for back in range(FLOW_MONTHS - 1, -1, -1):
        ym = shift_month(year, month, -back)
        if ym < start:
            continue
        section = (await reports.month_report(*ym)).get(CURRENCY, {})
        income = section.get("income_total", 0.0)
        spending = section.get("expense_total", 0.0)
        net = round(income - spending, 2)
        flows.append({
            "month": _label(ym),
            "income": income,
            "spending": spending,
            "net": net,
            "savings_rate": round(net / income, 2) if income > 0 else None,
        })
    return flows


async def category_changes(year: int, month: int, until_day: Optional[int] = None) -> Dict[str, Any]:
    """Spending per category this month next to last month's (None before the data starts).

    With *until_day* (a month still running) last month counts only its first
    that many days, so three days are not set against thirty.
    """
    last_ym = shift_month(year, month, -1)
    start = await first_month()
    has_last = start is not None and last_ym >= start
    this = await spending_by_category(year, month)
    last = await spending_by_category(*last_ym, until_day=until_day) if has_last else {}
    names = list(this) + [name for name in last if name not in this]
    rows = [
        {"category": name, "this": this.get(name, 0.0), "last": last.get(name, 0.0) if has_last else None}
        for name in names
    ]
    return {"has_last": has_last, "compared_days": until_day if has_last else None, "rows": rows}


async def spending_by_category(
    year: int, month: int, until_day: Optional[int] = None, currency: str = CURRENCY,
) -> Dict[str, float]:
    """{category: spending} in *currency*, largest first, counted like the monthly report."""
    debt_categories = tuple(DEBT_CATEGORIES.values())
    last_day = min(until_day or 31, calendar.monthrange(year, month)[1])
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT COALESCE(category, ?) AS category, SUM(amount - COALESCE(shared_amount, 0)) AS total "
            "FROM transactions WHERE type = 'debit' AND currency = ? AND timestamp >= ? AND timestamp < ? "
            "AND " + COUNTED_ONLY + " AND COALESCE(category, '') NOT IN (?, ?, ?, ?) "
            "GROUP BY 1 HAVING total > 0 ORDER BY total DESC, category",
            (
                reports.UNCATEGORIZED, currency,
                "%04d-%02d-01" % (year, month), "%04d-%02d-%02d 99" % (year, month, last_day),
                *debt_categories,
            ),
        )
        rows = await cursor.fetchall()
    return {row["category"]: from_tiyin(row["total"]) for row in rows}


async def usd_spending(year: int, month: int) -> Dict[str, Any]:
    """Dollar spending per category, a total of its own beside the sum figures."""
    by_category = await spending_by_category(year, month, currency="USD")
    return {
        "total": round(sum(by_category.values()), 2),
        "rows": [{"category": name, "total": total} for name, total in by_category.items()],
    }


async def daily_series(year: int, month: int) -> Dict[str, Any]:
    """Spending per day this month, and last month's for comparison (None before the data)."""
    last_ym = shift_month(year, month, -1)
    start = await first_month()
    has_last = start is not None and last_ym >= start
    return {
        "this": await reports.daily_spending(year, month, CURRENCY),
        "last": await reports.daily_spending(*last_ym, CURRENCY) if has_last else None,
    }


async def top_merchants(year: int, month: int) -> List[Dict[str, Any]]:
    debt_categories = tuple(DEBT_CATEGORIES.values())
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT COALESCE(NULLIF(merchant, ''), description) AS merchant, COUNT(*) AS count, "
            "SUM(amount - COALESCE(shared_amount, 0)) AS total "
            "FROM transactions WHERE type = 'debit' AND currency = ? AND timestamp LIKE ? "
            "AND " + COUNTED_ONLY + " AND COALESCE(category, '') NOT IN (?, ?, ?, ?) "
            "GROUP BY 1 HAVING total > 0 ORDER BY total DESC, merchant LIMIT ?",
            (CURRENCY, "%04d-%02d%%" % (year, month), *debt_categories, TOP_MERCHANTS),
        )
        rows = await cursor.fetchall()
    return [{"merchant": r["merchant"], "total": from_tiyin(r["total"]), "count": r["count"]} for r in rows]


def pace(spending: float, year: int, month: int, today: date) -> Dict[str, Any]:
    """Average spend per day so far, and the month's total at that pace (current month only)."""
    days_in_month = calendar.monthrange(year, month)[1]
    is_current = (today.year, today.month) == (year, month)
    days = today.day if is_current else days_in_month
    average = round(spending / days, 2)
    projected = round(average * days_in_month, 2) if is_current and days >= MIN_DAYS_TO_PROJECT else None
    return {"days": days, "average_daily": average, "projected": projected}


def safe_to_spend(income: float, spending: float, year: int, month: int, today: date) -> Optional[Dict[str, Any]]:
    """What is left of this month's income, per day still to come (today included).

    *income* and *spending* are the month's UZS totals from reports.month_report,
    so nothing is counted twice and dollars never enter. Worked in tiyin and
    rounded down, so the figure never promises more than is there. Only for the
    current month (None otherwise). ``status`` is "ok", "no_income" (nothing
    earned yet this month) or "spent" (spending has reached income); only "ok"
    has a ``per_day``.
    """
    if (today.year, today.month) != (year, month):
        return None
    days_left = calendar.monthrange(year, month)[1] - today.day + 1
    earned = to_tiyin(income)
    left = earned - to_tiyin(spending)
    if earned <= 0:
        status = "no_income"
    elif left <= 0:
        status = "spent"
    else:
        status = "ok"
    per_day = from_tiyin(left // days_left) if status == "ok" else None
    return {"status": status, "left": from_tiyin(left), "days_left": days_left, "per_day": per_day}


def net_worth(balances: List[Dict[str, Any]], rate: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Cards plus cash in sum, dollars converted at *rate*; no single total without a rate."""
    def total(currency: str, cards: bool) -> float:
        return round(sum(
            b["amount"] for b in balances
            if b["amount"] is not None and b["currency"] == currency and b["account"].startswith("***") == cards
        ), 2)

    cards = total(CURRENCY, True)
    cash_uzs = total(CURRENCY, False)
    usd = round(total("USD", False) + total("USD", True), 2)
    sums = cards + cash_uzs
    if usd and rate is None:
        grand = None
    else:
        grand = round(sums + usd * (rate["rate"] if rate else 0), 2)
    return {
        "cards": cards, "cash_uzs": cash_uzs, "usd": usd,
        "rate": rate["rate"] if rate else None, "rate_date": rate["date"] if rate else None,
        "total": grand,
    }
