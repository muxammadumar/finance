"""Telegram bot command and callback handlers."""

from __future__ import annotations

import logging
from typing import Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
)

from backend.services import transactions as svc
from backend.bot.notifications import (
    CATEGORIES,
    send_transaction_notification,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# State: track which transaction a user is currently labelling via free text
# ---------------------------------------------------------------------------

# chat_id -> transaction_id
_pending_custom_category = {}  # type: dict[int, int]


# ---------------------------------------------------------------------------
# /start
# ---------------------------------------------------------------------------

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start -- greet the user."""
    await update.message.reply_text(
        "Hello! I help you categorise your transactions.\n\n"
        "Commands:\n"
        "/uncategorized - show transactions needing a category\n\n"
        "When a new transaction arrives I will send it here with "
        "category buttons. You can also reply with any text to set "
        "a custom category."
    )


# ---------------------------------------------------------------------------
# /uncategorized
# ---------------------------------------------------------------------------

async def uncategorized_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show the list of uncategorized transactions with category buttons."""
    rows = await svc.get_uncategorized()
    if not rows:
        await update.message.reply_text("All transactions are categorized!")
        return

    # Send first 10 to avoid flooding
    count = len(rows)
    shown = rows[:10]
    for tx in shown:
        await send_transaction_notification(
            context.bot, str(update.effective_chat.id), tx
        )

    if count > 10:
        await update.message.reply_text(
            "%d more uncategorized transactions not shown." % (count - 10)
        )


# ---------------------------------------------------------------------------
# Inline-keyboard callback: quick category pick
# ---------------------------------------------------------------------------

async def category_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle inline keyboard button presses.

    Callback data format: ``cat:<tx_id>:<category>``
    """
    query = update.callback_query
    await query.answer()

    data = query.data or ""
    parts = data.split(":", 2)
    if len(parts) != 3 or parts[0] != "cat":
        return

    try:
        tx_id = int(parts[1])
    except (ValueError, IndexError):
        return
    category = parts[2]

    if category == "Other":
        # Ask user to type a custom category
        chat_id = update.effective_chat.id
        _pending_custom_category[chat_id] = tx_id
        await query.edit_message_text(
            text=query.message.text + "\n\nType your custom category:"
        )
        return

    tx = await svc.categorize_transaction(tx_id, category)
    if tx is None:
        await query.edit_message_text(text="Transaction not found.")
        return

    await query.edit_message_text(
        text=query.message.text.rsplit("\nSelect category:", 1)[0]
        + "\n\nCategorized as: %s" % category
    )


# ---------------------------------------------------------------------------
# Free-text messages: custom category input
# ---------------------------------------------------------------------------

async def text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle plain text messages as custom category names."""
    chat_id = update.effective_chat.id
    tx_id = _pending_custom_category.pop(chat_id, None)  # type: Optional[int]

    if tx_id is None:
        # No pending transaction -- ignore or give a hint.
        await update.message.reply_text(
            "No transaction waiting for a category. "
            "Use /uncategorized to see pending ones."
        )
        return

    category = update.message.text.strip()
    if not category:
        await update.message.reply_text("Category cannot be empty. Try again:")
        _pending_custom_category[chat_id] = tx_id
        return

    tx = await svc.categorize_transaction(tx_id, category)
    if tx is None:
        await update.message.reply_text("Transaction not found.")
        return

    await update.message.reply_text(
        "Transaction #%d categorized as: %s" % (tx_id, category)
    )


# ---------------------------------------------------------------------------
# Registration helper
# ---------------------------------------------------------------------------

def register_handlers(application):
    """Add all handlers to a ``telegram.ext.Application``."""
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("uncategorized", uncategorized_command))
    application.add_handler(CallbackQueryHandler(category_callback))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, text_message)
    )
