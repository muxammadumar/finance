"""Who owes whom: a per-person debt ledger.

Each row of ``debt_entries`` moves one person's balance; the balance is the
sum. Positive amounts mean the person owes the user, negative that the user
owes them. Entries come from:

- an IOU with no money moving now ("Javohir owes me 100k"),
- a split payment (others' shares of something the user paid for),
- a transaction that is itself a loan or a repayment (category Lent money,
  Debt returned, Borrowed money or Debt repayment).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from backend.bot.fmt import money
from backend.db.models import from_tiyin, to_tiyin
from backend.db.session import get_db

DEBT_CATEGORIES = {
    "lent": "Lent money",
    "returned": "Debt returned",
    "borrowed": "Borrowed money",
    "repaid": "Debt repayment",
}
DEBT_TYPE_BY_CATEGORY = {category: kind for kind, category in DEBT_CATEGORIES.items()}
# The direction money moves for each debt type, as a transaction type.
DEBT_TX_TYPE = {"lent": "debit", "repaid": "debit", "returned": "credit", "borrowed": "credit"}
# Effect on "they owe me": lending or repaying raises it, the rest lowers it.
_SIGN = {"lent": 1, "repaid": 1, "returned": -1, "borrowed": -1}


class DebtError(Exception):
    """A debt can't be recorded as asked; message is user-facing."""


def signed_amount(debt_type: str, amount_tiyin: int) -> int:
    return _SIGN[debt_type] * amount_tiyin


async def _canonical_person(db, name: str) -> str:
    """Reuse the first spelling of a name already in the ledger (case-insensitive)."""
    clean = " ".join((name or "").split())
    if not clean:
        raise DebtError("Say the person's name")
    cursor = await db.execute(
        "SELECT person FROM debt_entries WHERE lower(person) = lower(?) ORDER BY id LIMIT 1",
        (clean,),
    )
    row = await cursor.fetchone()
    return row["person"] if row else clean


async def add_entry(
    db,
    person: str,
    amount_tiyin: int,
    currency: str,
    note: Optional[str],
    timestamp: str,
    transaction_id: Optional[int] = None,
) -> None:
    """Insert one ledger row on an open connection (the caller commits)."""
    await db.execute(
        "INSERT INTO debt_entries (person, amount, currency, note, timestamp, transaction_id) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (await _canonical_person(db, person), amount_tiyin, currency, note, timestamp, transaction_id),
    )


async def add_iou(
    person: str, direction: str, amount: float, currency: str, note: Optional[str], timestamp: str
) -> None:
    """A debt with no money moving now: ``owes_me`` or ``i_owe``."""
    sign = 1 if direction == "owes_me" else -1
    async with get_db() as db:
        await add_entry(db, person, sign * to_tiyin(amount), currency, note, timestamp)
        await db.commit()


async def _get_transaction(db, tx_id: int) -> Dict[str, Any]:
    cursor = await db.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,))
    tx = await cursor.fetchone()
    if tx is None:
        raise DebtError("That transaction no longer exists")
    return tx


async def split_transaction(tx_id: int, shares: Sequence[Tuple[str, float]], note: Optional[str] = None) -> None:
    """Others' shares of a payment the user made: each now owes their share.

    Only the user's own part then counts as spending (``shared_amount``).
    """
    async with get_db() as db:
        tx = await _get_transaction(db, tx_id)
        if tx["type"] != "debit":
            raise DebtError("Only money you paid can be split")
        total = sum(to_tiyin(amount) for _, amount in shares)
        already = tx["shared_amount"] or 0
        if total <= 0 or total + already > tx["amount"]:
            raise DebtError("The shares (%s) add up to more than the payment (%s)" % (
                money(from_tiyin(total + already), tx["currency"]), money(from_tiyin(tx["amount"]), tx["currency"])))

        note = note or "share of %s" % (tx["merchant"] or "payment")
        for person, amount in shares:
            await add_entry(db, person, to_tiyin(amount), tx["currency"], note, tx["timestamp"], tx_id)
        await db.execute(
            "UPDATE transactions SET shared_amount = ? WHERE id = ?", (already + total, tx_id)
        )
        await db.commit()


async def record_debt_payment(tx_id: int, person: str, debt_type: str) -> None:
    """Mark a transaction as a loan or repayment with *person*."""
    async with get_db() as db:
        tx = await _get_transaction(db, tx_id)
        if tx["type"] != DEBT_TX_TYPE[debt_type]:
            raise DebtError("That does not fit the direction of this payment")
        await add_entry(
            db, person, signed_amount(debt_type, tx["amount"]), tx["currency"],
            tx["merchant"], tx["timestamp"], tx_id,
        )
        await db.execute(
            "UPDATE transactions SET category = ? WHERE id = ?", (DEBT_CATEGORIES[debt_type], tx_id)
        )
        await db.commit()


async def person_history(person: str) -> Dict[str, Any]:
    """One person's open balance per currency and all their entries, newest first."""
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT * FROM debt_entries WHERE lower(person) = lower(?) ORDER BY timestamp DESC, id DESC",
            (" ".join(person.split()),),
        )
        rows = await cursor.fetchall()

    totals = {}  # type: Dict[str, int]
    for row in rows:
        totals[row["currency"]] = totals.get(row["currency"], 0) + row["amount"]
    return {
        "person": rows[-1]["person"] if rows else person,
        "balance": [
            {"currency": currency, "amount": from_tiyin(total)}
            for currency, total in sorted(totals.items()) if total
        ],
        "entries": [
            {
                "id": r["id"],
                "amount": from_tiyin(r["amount"]),
                "currency": r["currency"],
                "note": r["note"],
                "timestamp": r["timestamp"],
                "transaction_id": r["transaction_id"],
            }
            for r in rows
        ],
    }


async def settle(person: str, currency: str, timestamp: str) -> None:
    """Close the open balance with *person* in *currency* (paid outside the tracker)."""
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total FROM debt_entries "
            "WHERE lower(person) = lower(?) AND currency = ?",
            (" ".join(person.split()), currency),
        )
        total = (await cursor.fetchone())["total"]
        if not total:
            raise DebtError("Nothing is open with %s in %s" % (person, currency))
        await add_entry(db, person, -total, currency, "settled", timestamp)
        await db.commit()


async def person_balances() -> List[Dict[str, Any]]:
    """Open balances per person and currency; settled ones are left out."""
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT person, currency, SUM(amount) AS total FROM debt_entries "
            "GROUP BY lower(person), currency HAVING SUM(amount) != 0 "
            "ORDER BY total DESC, person"
        )
        rows = await cursor.fetchall()
    return [{"person": r["person"], "currency": r["currency"], "amount": from_tiyin(r["total"])} for r in rows]
