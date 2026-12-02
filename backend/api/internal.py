"""Internal endpoints called by the scraper (not user-facing)."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.services import transactions as svc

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
    """Send *tx* to the bot chat with category buttons.

    Returns False when the bot isn't configured. Raises if Telegram fails.
    """
    if _bot is None or not _chat_id:
        logger.warning("Bot not configured -- skipping notification for tx %s", tx["id"])
        return False

    # Import here to avoid circular imports at module level
    from backend.bot.notifications import send_transaction_notification

    await send_transaction_notification(_bot, _chat_id, tx)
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
