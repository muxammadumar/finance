"""Link transfers between the user's own cards.

Moving money from one card to another shows up as two transactions: a debit
on the source card and a credit on the destination card, seconds or minutes
apart and from different sources (CardXabar, Uzum SMS). Counted separately
they inflate both spending and income, so the two legs are linked and marked
``kind = 'transfer'``; analytics skip them.

Every card in the database is one of the user's own, so a debit and a credit
on two different cards with the same amount and currency close together in
time are taken to be one transfer.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from backend.db.session import get_db
from backend.services import transactions as svc

logger = logging.getLogger(__name__)

TRANSFER_KIND = "transfer"
TRANSFER_CATEGORY = "Transfer"
# The two legs arrive from different sources whose clocks differ by a few
# minutes (bank time vs SMS arrival time).
TRANSFER_WINDOW = timedelta(minutes=10)
_TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M"
_OPPOSITE_TYPE = {"debit": "credit", "credit": "debit"}
_CARD_PREFIX = "***"


async def link_transfer(tx_id: int) -> Optional[Dict[str, Any]]:
    """Link *tx_id* to the other leg of a transfer, if there is one.

    Returns the other leg (as from ``get_transaction``) when linked, else None.
    """
    async with get_db() as db:
        cursor = await db.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,))
        tx = await cursor.fetchone()
        pair = await _find_other_leg(db, tx) if tx else None
        if pair is None:
            return None

        for this_id, other_id in ((tx_id, pair["id"]), (pair["id"], tx_id)):
            await db.execute(
                "UPDATE transactions "
                "SET kind = ?, linked_tx_id = ?, category = COALESCE(category, ?) "
                "WHERE id = ?",
                (TRANSFER_KIND, other_id, TRANSFER_CATEGORY, this_id),
            )
        await db.commit()

    logger.info("[transfer] linked tx #%d <-> #%d", tx_id, pair["id"])
    return await svc.get_transaction(pair["id"])


async def _find_other_leg(db, tx: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    # Only bank-reported card legs pair up by themselves; cash entries and
    # rows already marked (adjustment, exchange) are linked explicitly or never.
    if (tx["linked_tx_id"] is not None or not (tx["card"] or "").startswith(_CARD_PREFIX)
            or tx["kind"] or tx["type"] not in _OPPOSITE_TYPE):
        return None
    try:
        when = datetime.strptime(tx["timestamp"], _TIMESTAMP_FORMAT)
    except (TypeError, ValueError):
        return None

    cursor = await db.execute(
        "SELECT * FROM transactions "
        "WHERE id != ? AND type = ? AND amount = ? AND currency = ? "
        "AND card LIKE '***%' AND card != ? AND linked_tx_id IS NULL AND COALESCE(kind, '') = '' "
        "AND timestamp BETWEEN ? AND ? "
        "ORDER BY ABS(julianday(timestamp) - julianday(?)), id "
        "LIMIT 1",
        (
            tx["id"],
            _OPPOSITE_TYPE[tx["type"]],
            tx["amount"],
            tx["currency"],
            tx["card"],
            (when - TRANSFER_WINDOW).strftime(_TIMESTAMP_FORMAT),
            (when + TRANSFER_WINDOW).strftime(_TIMESTAMP_FORMAT),
            tx["timestamp"],
        ),
    )
    return await cursor.fetchone()


async def link_all_transfers() -> int:
    """Link every unlinked transfer pair in the database. Returns pairs linked.

    Idempotent: already-linked rows are skipped, so it is safe on every start.
    """
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT id FROM transactions WHERE linked_tx_id IS NULL ORDER BY id"
        )
        ids = [row["id"] for row in await cursor.fetchall()]

    linked = 0
    for tx_id in ids:
        if await link_transfer(tx_id) is not None:
            linked += 1
    return linked
