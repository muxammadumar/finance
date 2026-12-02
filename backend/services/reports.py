"""Numbers behind the bot's /month, /balance and /debts reports.

Amounts in different currencies are never added together: every result is
keyed or labelled by currency. Transfers and exchanges are left out of
income and spending (they only move money), but they do count towards a
cash account's balance.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List

from backend.db.models import from_tiyin
from backend.db.session import get_db
from backend.services.accounts import is_card
from backend.services.transactions import COUNTED_ONLY

UNCATEGORIZED = "Uncategorized"
DEFAULT_CURRENCY = "UZS"
_KNOWN_CURRENCIES = ("UZS", "USD")

# Debt categories (backend/bot/notifications.py) and which way they move.
_LENT, _RETURNED = "Lent money", "Debt returned"
_BORROWED, _REPAID = "Borrowed money", "Debt repayment"


async def month_report(year: int, month: int) -> Dict[str, Dict[str, Any]]:
    """Income and spending per category for one month, per currency.

    Returns ``{currency: {"income": [(category, total)], "expense": [...],
    "income_total": x, "expense_total": y}}``; categories largest first.
    """
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT currency, type, COALESCE(category, ?) AS category, SUM(amount) AS total "
            "FROM transactions WHERE timestamp LIKE ? AND " + COUNTED_ONLY + " "
            "GROUP BY currency, type, COALESCE(category, ?) "
            "ORDER BY total DESC, category",
            (UNCATEGORIZED, "%04d-%02d%%" % (year, month), UNCATEGORIZED),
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
    currency = _currency_of(account)
    cursor = await db.execute(
        "SELECT COALESCE(SUM(CASE WHEN type = 'credit' THEN amount ELSE -amount END), 0) AS net "
        "FROM transactions WHERE card = ? AND currency = ?",
        (account, currency),
    )
    row = await cursor.fetchone()
    return {"currency": currency, "amount": from_tiyin(row["net"]), "as_of": None}


def _currency_of(account: str) -> str:
    """Cash accounts are named after their currency, e.g. 'Cash USD'."""
    suffix = account.rsplit(" ", 1)[-1].upper()
    return suffix if suffix in _KNOWN_CURRENCIES else DEFAULT_CURRENCY


async def debts() -> Dict[str, Dict[str, float]]:
    """Open debts per currency: what others owe you and what you owe."""
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT currency, category, SUM(amount) AS total FROM transactions "
            "WHERE category IN (?, ?, ?, ?) GROUP BY currency, category",
            (_LENT, _RETURNED, _BORROWED, _REPAID),
        )
        rows = await cursor.fetchall()

    totals = defaultdict(lambda: defaultdict(int))  # type: Dict[str, Dict[str, int]]
    for row in rows:
        totals[row["currency"]][row["category"]] += row["total"]

    # Nets can be negative: a repayment recorded here may be for a debt from
    # before tracking started. Display decides how to show that.
    return {
        currency: {
            "lent": from_tiyin(t[_LENT]),
            "returned": from_tiyin(t[_RETURNED]),
            "borrowed": from_tiyin(t[_BORROWED]),
            "repaid": from_tiyin(t[_REPAID]),
            "owed_to_you": from_tiyin(t[_LENT] - t[_RETURNED]),
            "you_owe": from_tiyin(t[_BORROWED] - t[_REPAID]),
        }
        for currency, t in totals.items()
    }
