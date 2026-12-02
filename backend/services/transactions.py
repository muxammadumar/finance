"""Transaction service layer.

All public functions use the shared ``get_db`` async context manager from
``backend.db.session`` so callers never deal with raw connections.  Monetary
values are returned as floats (converted from tiyin) for API consumption.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from backend.db.models import from_tiyin
from backend.db.session import get_db

# Filter value for transactions without a category (as shown in reports).
UNCATEGORIZED = "Uncategorized"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _row_to_dict(row: dict) -> dict:
    """Convert a raw DB row to an API-friendly dict.

    Amounts and balances are divided by 100 (tiyin -> UZS float).
    """
    d = dict(row)
    d["amount"] = from_tiyin(d["amount"])
    d["balance"] = from_tiyin(d["balance"]) if d.get("balance") is not None else None
    if d.get("shared_amount") is not None:
        d["shared_amount"] = from_tiyin(d["shared_amount"])
    return d


async def search_transactions(
    month_prefix: Optional[str] = None,
    card: Optional[str] = None,
    category: Optional[str] = None,
    tx_type: Optional[str] = None,
    query: Optional[str] = None,
    page: int = 1,
    per_page: int = 50,
) -> Tuple[List[Dict[str, Any]], int]:
    """Newest-first page of transactions for the web app, with filters and text search."""
    conditions = []  # type: List[str]
    params = []  # type: List[Any]
    if month_prefix:
        conditions.append("timestamp LIKE ?")
        params.append(month_prefix + "%")
    if card:
        conditions.append("card = ?")
        params.append(card)
    if category == UNCATEGORIZED:
        conditions.append("category IS NULL")
    elif category:
        conditions.append("category = ?")
        params.append(category)
    if tx_type:
        conditions.append("type = ?")
        params.append(tx_type)
    if query:
        like = "%" + query.strip() + "%"
        conditions.append(
            "(merchant LIKE ? OR description LIKE ? OR notes LIKE ? OR category LIKE ? OR card LIKE ?)"
        )
        params.extend([like] * 5)
    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    async with get_db() as db:
        cur = await db.execute("SELECT COUNT(*) AS cnt FROM transactions %s" % where, params)
        total = (await cur.fetchone())["cnt"]
        cur = await db.execute(
            "SELECT * FROM transactions %s ORDER BY timestamp DESC, id DESC LIMIT ? OFFSET ?" % where,
            params + [per_page, (page - 1) * per_page],
        )
        rows = await cur.fetchall()
    return [_row_to_dict(r) for r in rows], total


async def set_transfer_kind(tx_id: int, is_transfer: bool) -> Optional[Dict[str, Any]]:
    """Mark a transaction as a transfer between own accounts, or undo it.

    Undoing also unlinks the other leg of an automatically matched transfer.
    """
    async with get_db() as db:
        if is_transfer:
            await db.execute(
                "UPDATE transactions SET kind = 'transfer', category = 'Transfer' WHERE id = ?", (tx_id,)
            )
        else:
            cur = await db.execute("SELECT linked_tx_id FROM transactions WHERE id = ?", (tx_id,))
            row = await cur.fetchone()
            ids = [tx_id] + ([row["linked_tx_id"]] if row and row["linked_tx_id"] else [])
            for this_id in ids:
                await db.execute(
                    "UPDATE transactions SET kind = NULL, linked_tx_id = NULL, "
                    "category = CASE WHEN category = 'Transfer' THEN NULL ELSE category END "
                    "WHERE id = ? AND kind = 'transfer'",
                    (this_id,),
                )
        await db.commit()
    return await get_transaction(tx_id)


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

async def get_transactions(
    tx_type: Optional[str] = None,
    card: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    page: int = 1,
    per_page: int = 25,
) -> Tuple[List[Dict[str, Any]], int]:
    """Return a paginated list of transactions with optional filters.

    Returns ``(rows, total_count)`` so callers can build pagination metadata.
    """
    conditions = []  # type: List[str]
    params = []  # type: List[Any]

    if tx_type:
        conditions.append("type = ?")
        params.append(tx_type)
    if card:
        conditions.append("card = ?")
        params.append(card)
    if date_from:
        conditions.append("timestamp >= ?")
        params.append(date_from)
    if date_to:
        conditions.append("timestamp <= ?")
        params.append(date_to)

    where = ""
    if conditions:
        where = "WHERE " + " AND ".join(conditions)

    async with get_db() as db:
        # Total count for pagination
        cur = await db.execute(
            "SELECT COUNT(*) AS cnt FROM transactions %s" % where,
            params,
        )
        row = await cur.fetchone()
        total = row["cnt"]

        # Paginated results
        offset = (page - 1) * per_page
        cur = await db.execute(
            "SELECT * FROM transactions %s ORDER BY timestamp DESC LIMIT ? OFFSET ?"
            % where,
            params + [per_page, offset],
        )
        rows = await cur.fetchall()

    return [_row_to_dict(r) for r in rows], total


async def get_transaction(tx_id: int) -> Optional[Dict[str, Any]]:
    """Return a single transaction by id, or None."""
    async with get_db() as db:
        cur = await db.execute(
            "SELECT * FROM transactions WHERE id = ?", (tx_id,)
        )
        row = await cur.fetchone()
    if row is None:
        return None
    return _row_to_dict(row)


async def categorize_transaction(
    tx_id: int,
    category: str,
    notes: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Set category (and optional notes) on a transaction.  Returns updated row."""
    async with get_db() as db:
        await db.execute(
            "UPDATE transactions SET category = ?, notes = ? WHERE id = ?",
            (category, notes, tx_id),
        )
        await db.commit()
        cur = await db.execute(
            "SELECT * FROM transactions WHERE id = ?", (tx_id,)
        )
        row = await cur.fetchone()
    if row is None:
        return None
    return _row_to_dict(row)


async def get_uncategorized() -> List[Dict[str, Any]]:
    """Return all transactions where category IS NULL."""
    async with get_db() as db:
        cur = await db.execute(
            "SELECT * FROM transactions WHERE category IS NULL "
            "ORDER BY timestamp DESC"
        )
        rows = await cur.fetchall()
    return [_row_to_dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------

# Moves between the user's own cards (backend/services/transfers.py) and
# currency exchanges (e.g. UZS card -> Cash USD) are neither spending nor
# income: money only changes place or currency.
COUNTED_ONLY = "COALESCE(kind, '') NOT IN ('transfer', 'exchange', 'adjustment')"
# Amounts are only ever summed within one currency.
DEFAULT_CURRENCY = "UZS"


async def get_monthly_summary(year: int, month: int, currency: str = DEFAULT_CURRENCY) -> Dict[str, Any]:
    """Aggregate debit/credit totals in *currency* for a given year-month."""
    # Transactions use timestamp format "YYYY-MM-DD HH:MM"
    prefix = "%04d-%02d" % (year, month)

    async with get_db() as db:
        cur = await db.execute(
            "SELECT "
            "  COALESCE(SUM(CASE WHEN type='debit' THEN amount ELSE 0 END),0) AS total_debit, "
            "  COALESCE(SUM(CASE WHEN type='credit' THEN amount ELSE 0 END),0) AS total_credit, "
            "  COUNT(*) AS tx_count "
            "FROM transactions "
            "WHERE timestamp LIKE ? AND currency = ? AND " + COUNTED_ONLY,
            (prefix + "%", currency),
        )
        row = await cur.fetchone()

    total_debit = from_tiyin(row["total_debit"])
    total_credit = from_tiyin(row["total_credit"])
    return {
        "total_debit": total_debit,
        "total_credit": total_credit,
        "net": total_credit - total_debit,
        "tx_count": row["tx_count"],
    }


async def get_balance_trend(days: int = 30) -> List[Dict[str, Any]]:
    """Return balance snapshots over the last *days* days."""
    async with get_db() as db:
        cur = await db.execute(
            "SELECT timestamp, balance FROM transactions "
            "WHERE balance IS NOT NULL "
            "AND date(timestamp) >= date('now', ?)"
            "ORDER BY timestamp ASC",
            ("-%d days" % days,),
        )
        rows = await cur.fetchall()

    return [
        {"timestamp": r["timestamp"], "balance": from_tiyin(r["balance"])}
        for r in rows
    ]


async def get_spending_by_merchant(currency: str = DEFAULT_CURRENCY) -> List[Dict[str, Any]]:
    """Return total spending in *currency* grouped by merchant (debits only)."""
    async with get_db() as db:
        cur = await db.execute(
            "SELECT merchant, SUM(amount) AS total "
            "FROM transactions "
            "WHERE type = 'debit' AND merchant IS NOT NULL AND currency = ? AND " + COUNTED_ONLY + " "
            "GROUP BY merchant "
            "ORDER BY total DESC",
            (currency,),
        )
        rows = await cur.fetchall()

    return [
        {"merchant": r["merchant"], "total": from_tiyin(r["total"])}
        for r in rows
    ]


async def get_daily_spending(currency: str = DEFAULT_CURRENCY) -> List[Dict[str, Any]]:
    """Return daily spending totals in *currency* (debits only)."""
    async with get_db() as db:
        cur = await db.execute(
            "SELECT date(timestamp) AS date, SUM(amount) AS total "
            "FROM transactions "
            "WHERE type = 'debit' AND currency = ? AND " + COUNTED_ONLY + " "
            "GROUP BY date(timestamp) "
            "ORDER BY date DESC",
            (currency,),
        )
        rows = await cur.fetchall()

    return [
        {"date": r["date"], "total": from_tiyin(r["total"])}
        for r in rows
    ]


async def get_categories() -> List[str]:
    """Return distinct non-null categories."""
    async with get_db() as db:
        cur = await db.execute(
            "SELECT DISTINCT category FROM transactions "
            "WHERE category IS NOT NULL "
            "ORDER BY category"
        )
        rows = await cur.fetchall()

    return [r["category"] for r in rows]


async def get_cards() -> List[str]:
    """Return distinct non-null card identifiers."""
    async with get_db() as db:
        cur = await db.execute(
            "SELECT DISTINCT card FROM transactions "
            "WHERE card IS NOT NULL "
            "ORDER BY card"
        )
        rows = await cur.fetchall()

    return [r["card"] for r in rows]
