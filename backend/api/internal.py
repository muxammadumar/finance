"""Internal endpoints called by the scraper (not user-facing)."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.services import transactions as svc
from backend.services.auto_category import apply_usual_category
from backend.services.transfers import link_transfer

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/internal", tags=["internal"])

# Will be set by main.py after the bot is initialised.
_bot = None
_chat_id = None


def set_bot(bot, chat_id: str):
    """Store references so the notify endpoint can send Telegram messages."""
    global _bot, _chat_id
    _bot = bot
    _chat_id = chat_id


class NotifyBody(BaseModel):
    transaction_id: int


async def notify_transaction(tx: dict) -> bool:
    """Handle a newly saved transaction and tell the user about it.

    If *tx* is the second leg of a move between the user's own cards, both
    legs are linked as a transfer and the bot says so. Otherwise, if the
    user always files this merchant the same way, *tx* is filed so and the
    bot offers a change; else the bot sends *tx* with category buttons.

    Then any budget that this spending pushed past 80% or 100% is reported.

    Filing happens even without a bot. Returns False when the bot isn't
    configured. Raises if Telegram fails (budget alerts never raise).
    """
    other_leg = await link_transfer(tx["id"])
    category = None
    if other_leg is None:
        category = await apply_usual_category(tx["id"])

    if _bot is None or not _chat_id:
        logger.warning("Bot not configured -- skipping notification for tx %s", tx["id"])
        return False

    # Import here to avoid circular imports at module level
    from backend.bot.notifications import (
        send_auto_categorized_notification,
        send_budget_alerts_safely,
        send_transaction_notification,
        send_transfer_notification,
    )

    if other_leg is not None:
        await send_transfer_notification(_bot, _chat_id, tx, other_leg)
    elif category is not None:
        await send_auto_categorized_notification(_bot, _chat_id, tx, category)
    else:
        await send_transaction_notification(_bot, _chat_id, tx)
    # After the transaction's own message; logged, never fails the notification.
    await send_budget_alerts_safely(_bot, _chat_id)
    return True


@router.post("/notify")
async def notify(body: NotifyBody):
    """Send a Telegram notification for a newly scraped transaction."""
    tx = await svc.get_transaction(body.transaction_id)
    if tx is None:
        raise HTTPException(status_code=404, detail="Transaction not found")

    try:
        sent = await notify_transaction(tx)
    except Exception:
        logger.exception("Failed to send notification for tx %s", body.transaction_id)
        raise HTTPException(status_code=502, detail="Failed to send Telegram notification")

    if not sent:
        return {"status": "skipped", "reason": "bot_not_configured"}
    return {"status": "sent", "transaction_id": body.transaction_id}
