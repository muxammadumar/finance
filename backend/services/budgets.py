"""Monthly spending limits per category, in sum, and the alerts they raise.

Spending is counted exactly as on the Stats tab (backend/services/stats.py):
UZS debits only, no transfers, exchanges, adjustments or debt moves, and of a
split payment only the user's own share. A budget is the same limit every
month. The bot warns at 80% and at 100%, each once per category and month;
budget_alerts remembers what was sent, so a restart never repeats one.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from backend.db.models import from_tiyin, to_tiyin
from backend.db.session import get_db
from backend.services import stats

ALERT_LEVELS = (80, 100)  # percent of the limit
_PERCENT = 100

Alert = Tuple[str, int, Dict[str, Any]]


async def set_budget(category: str, amount: Optional[float]) -> None:
    """Set *category*'s monthly limit in sum; None or zero removes it.

    Changing a limit forgets the alerts already sent for it, so the new
    limit warns again when it is reached.
    """
    async with get_db() as db:
        if amount is None or amount <= 0:
            await db.execute("DELETE FROM budgets WHERE category = ?", (category,))
        else:
            await db.execute(
                "INSERT INTO budgets (category, amount) VALUES (?, ?) "
                "ON CONFLICT(category) DO UPDATE SET amount = excluded.amount",
                (category, to_tiyin(amount)),
            )
        await db.execute("DELETE FROM budget_alerts WHERE category = ?", (category,))
        await db.commit()


async def list_budgets() -> Dict[str, float]:
    """{category: monthly limit in sum}, by category name."""
    async with get_db() as db:
        cursor = await db.execute("SELECT category, amount FROM budgets ORDER BY category")
        rows = await cursor.fetchall()
    return {row["category"]: from_tiyin(row["amount"]) for row in rows}


async def budget_status(year: int, month: int, today: date) -> List[Dict[str, Any]]:
    """Each budget against the month's spending, the fullest first.

    ``used`` is spent / limit (above 1 when over). ``projected`` is the
    month's spending at the pace so far, only for the current month and
    from day 7 (stats.pace), else None.
    """
    limits = await list_budgets()
    if not limits:
        return []
    spending = await stats.spending_by_category(year, month)
    rows = []
    for category, limit in limits.items():
        spent = spending.get(category, 0.0)
        rows.append({
            "category": category,
            "limit": limit,
            "spent": spent,
            "left": round(limit - spent, 2),
            "used": round(spent / limit, 4),
            "projected": stats.pace(spent, year, month, today)["projected"],
        })
    return sorted(rows, key=lambda row: (-row["used"], row["category"]))


async def due_alerts(year: int, month: int, today: Optional[date] = None) -> List[Alert]:
    """(category, level, status row) for each level reached and not yet sent.

    Each is recorded as it is returned, so a second call returns nothing
    until spending reaches the next level or the month changes.
    """
    rows = await budget_status(year, month, today or date(year, month, 1))
    label = "%04d-%02d" % (year, month)
    due = []  # type: List[Alert]
    async with get_db() as db:
        for row in rows:
            for level in ALERT_LEVELS:
                if row["spent"] * _PERCENT < level * row["limit"]:
                    break
                cursor = await db.execute(
                    "INSERT OR IGNORE INTO budget_alerts (category, month, level) VALUES (?, ?, ?)",
                    (row["category"], label, level),
                )
                if cursor.rowcount == 1:
                    due.append((row["category"], level, row))
        await db.commit()
    return due
