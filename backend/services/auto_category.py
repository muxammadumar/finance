"""File a new bank transaction by itself when its merchant is a habit.

Most card payments go to the same few places, and asking for a category
every time with eighteen buttons is noise. When the user has filed the last
payments at a merchant the same way, the bot files the new one itself and
offers a single "Change category" button instead.

The rule is deliberately conservative, because some merchant names are
person-to-person transfer services whose purpose differs every time:

- only card transactions (cash entries are typed with their purpose) with a
  merchant name and no category yet;
- look at the LOOKBACK most recent other transactions at the same merchant,
  of the same type (debit or credit), that have a category and are counted
  as spending or income (not transfers, exchanges or adjustments);
- at least MIN_AGREEING of them must exist and all of them must agree;
- debt categories (they need a person), "Transfer" and "Balance adjustment"
  are never repeated automatically.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from backend.db.session import get_db
from backend.services import transactions as svc
from backend.services.accounts import is_card
from backend.services.debts import DEBT_CATEGORIES
from backend.services.manual_entry import ADJUSTMENT_CATEGORY
from backend.services.transfers import TRANSFER_CATEGORY

MIN_AGREEING = 2
LOOKBACK = 3

_NEVER_REPEATED = frozenset(list(DEBT_CATEGORIES.values()) + [TRANSFER_CATEGORY, ADJUSTMENT_CATEGORY])


async def usual_category(tx: Dict[str, Any]) -> Optional[str]:
    """The category the user always gave this merchant lately, or None.

    *tx* is a transaction as returned by ``svc.get_transaction``. Only looks;
    nothing is written.
    """
    merchant = (tx.get("merchant") or "").strip()
    if not merchant or not is_card(tx.get("card") or ""):
        return None

    async with get_db() as db:
        cursor = await db.execute(
            "SELECT category FROM transactions "
            "WHERE merchant = ? AND type = ? AND id != ? "
            "AND category IS NOT NULL AND category != '' AND " + svc.COUNTED_ONLY + " "
            "ORDER BY timestamp DESC, id DESC LIMIT ?",
            (tx.get("merchant"), tx.get("type"), tx["id"], LOOKBACK),
        )
        rows = await cursor.fetchall()

    categories = {row["category"] for row in rows}
    if len(rows) < MIN_AGREEING or len(categories) != 1:
        return None
    (category,) = categories
    if category in _NEVER_REPEATED:
        return None
    return category


async def apply_usual_category(tx_id: int) -> Optional[str]:
    """File transaction *tx_id* by its merchant's history; return the category used.

    None when the transaction is missing, already has a category, or its
    merchant has no clear habit.
    """
    tx = await svc.get_transaction(tx_id)
    if tx is None or tx.get("category"):
        return None
    category = await usual_category(tx)
    if category is None:
        return None
    await svc.set_category(tx_id, category)
    return category
