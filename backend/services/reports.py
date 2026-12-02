"""Numbers behind the bot's /month, /balance and /debts reports.

Amounts in different currencies are never added together: every result is
keyed or labelled by currency. Transfers and exchanges are left out of
income and spending (they only move money), but they do count towards a
cash account's balance.
"""

from __future__ import annotations

import calendar
from typing import Any, Dict, List

from backend.db.models import from_tiyin
from backend.db.session import get_db
from backend.services.accounts import is_card
from backend.services.debts import DEBT_CATEGORIES
from backend.services.transactions import COUNTED_ONLY

UNCATEGORIZED = "Uncategorized"
DEFAULT_CURRENCY = "UZS"
_KNOWN_CURRENCIES = ("UZS", "USD")


async def month_report(year: int, month: int) -> Dict[str, Dict[str, Any]]:
    """Income and spending per category for one month, per currency.

    Returns ``{currency: {"income": [(category, total)], "expense": [...],
    "income_total": x, "expense_total": y}}``; categories largest first.
    """
    debt_categories = tuple(DEBT_CATEGORIES.values())
    async with get_db() as db:
        # Of a split payment only the user's own part is spending; loans and
        # repayments only move debts (see backend/services/debts.py).
        cursor = await db.execute(
            "SELECT currency, type, COALESCE(category, ?) AS category, "
            "SUM(CASE WHEN type = 'debit' THEN amount - COALESCE(shared_amount, 0) ELSE amount END) AS total "
            "FROM transactions WHERE timestamp LIKE ? AND " + COUNTED_ONLY + " "
            "AND COALESCE(category, '') NOT IN (?, ?, ?, ?) "
            "GROUP BY currency, type, COALESCE(category, ?) "
            "HAVING total > 0 "
            "ORDER BY total DESC, category",
            (UNCATEGORIZED, "%04d-%02d%%" % (year, month), *debt_categories, UNCATEGORIZED),
        )
        rows = await cursor.fetchall()

    report = {}  # type: Dict[str, Dict[str, Any]]
    for row in rows:
        section = report.setdefault(row["currency"], {
            "income": [], "expense": [], "income_total": 0.0, "expense_total": 0.0,
        })
        side = "income" if row["type"] == "credit" else "expense"
        total = from_tiyin(row["total"])
        section[side].append((row["category"], total))
        section[side + "_total"] = round(section[side + "_total"] + total, 2)
    return report


async def daily_spending(year: int, month: int, currency: str = DEFAULT_CURRENCY) -> List[float]:
    """Spending per day of the month (index 0 = the 1st), counted like month_report."""
    debt_categories = tuple(DEBT_CATEGORIES.values())
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT CAST(substr(timestamp, 9, 2) AS INTEGER) AS day, "
            "SUM(amount - COALESCE(shared_amount, 0)) AS total "
            "FROM transactions WHERE type = 'debit' AND currency = ? AND timestamp LIKE ? "
            "AND " + COUNTED_ONLY + " AND COALESCE(category, '') NOT IN (?, ?, ?, ?) "
            "GROUP BY day",
            (currency, "%04d-%02d%%" % (year, month), *debt_categories),
        )
        rows = await cursor.fetchall()

    totals = [0.0] * calendar.monthrange(year, month)[1]
    for row in rows:
        if 1 <= row["day"] <= len(totals):
            totals[row["day"] - 1] = from_tiyin(row["total"])
    return totals


async def balances(accounts: Dict[str, str]) -> List[Dict[str, Any]]:
    """Current balance per account, in the configured order.

    Cards: the balance the bank reported with its latest alert. Cash: all
    money in minus all money out.
    """
    result = []
    async with get_db() as db:
        for account, label in accounts.items():
            if is_card(account):
                row = await _latest_card_balance(db, account)
            else:
                row = await _cash_balance(db, account)
            result.append({"account": account, "label": label, **row})
    return result


async def _latest_card_balance(db, card: str) -> Dict[str, Any]:
    cursor = await db.execute(
        "SELECT balance, currency, timestamp FROM transactions "
        "WHERE card = ? AND balance IS NOT NULL ORDER BY timestamp DESC, id DESC LIMIT 1",
        (card,),
    )
    row = await cursor.fetchone()
    if row is None:
        return {"currency": DEFAULT_CURRENCY, "amount": None, "as_of": None}
    return {"currency": row["currency"], "amount": from_tiyin(row["balance"]), "as_of": row["timestamp"]}


async def _cash_balance(db, account: str) -> Dict[str, Any]:
    currency = currency_of(account)
    cursor = await db.execute(
        "SELECT COALESCE(SUM(CASE WHEN type = 'credit' THEN amount ELSE -amount END), 0) AS net "
        "FROM transactions WHERE card = ? AND currency = ?",
        (account, currency),
    )
    row = await cursor.fetchone()
    return {"currency": currency, "amount": from_tiyin(row["net"]), "as_of": None}


def currency_of(account: str) -> str:
    """Cash accounts are named after their currency, e.g. 'Cash USD'."""
    suffix = account.rsplit(" ", 1)[-1].upper()
    return suffix if suffix in _KNOWN_CURRENCIES else DEFAULT_CURRENCY


