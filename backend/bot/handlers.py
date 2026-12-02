"""Telegram bot command and callback handlers."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime
from typing import Dict, Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
)

from backend import config
from backend.services import transactions as svc
from backend.bot.notifications import send_transaction_notification
from backend.services.accounts import get_accounts
from backend.services.ai_entry import TASHKENT, AIEntryError, Entry, describe_entry, parse_text
from backend.services.manual_entry import EntrySaveError, save_entry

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
        "Hello! I track your money.\n\n"
        "Commands:\n"
        "/uncategorized - show transactions needing a category\n\n"
        "Bank transactions arrive here by themselves with category "
        "buttons. Cash and other things you can just type, e.g.:\n"
        "- spent 20$ cash on dinner\n"
        "- changed 100$ to 1.2m sum\n"
        "- withdrew 500k from uzcard\n"
        "- Ali paid back 200k\n"
        "I'll show what I understood and save it once you confirm."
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
        # Not answering "Other": read the text as a money record.
        await _propose_typed_entry(update)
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
# Typed entries: "spent 20$ cash on dinner" -> AI -> confirm -> save
# ---------------------------------------------------------------------------

# Entries waiting for the user's confirmation, by short random key. Lost on
# restart, which only means the user sends the text again.
_pending_entries = {}  # type: Dict[str, Entry]
_ENTRY_KEY_BYTES = 4


async def _propose_typed_entry(update: Update) -> None:
    accounts = get_accounts()
    try:
        entry = await parse_text(
            update.message.text,
            accounts,
            datetime.now(TASHKENT),
            api_key=config.OPENROUTER_API_KEY,
            model=config.OPENROUTER_MODEL,
        )
    except AIEntryError as exc:
        await update.message.reply_text("\U0001f914 %s" % exc)
        return

    key = secrets.token_hex(_ENTRY_KEY_BYTES)
    _pending_entries[key] = entry
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Save", callback_data="ai:save:%s" % key),
        InlineKeyboardButton("❌ Cancel", callback_data="ai:cancel:%s" % key),
    ]])
    await update.message.reply_text(
        "I understood:\n%s" % describe_entry(entry, accounts), reply_markup=keyboard
    )


async def ai_entry_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle the Save / Cancel buttons under a proposed typed entry."""
    query = update.callback_query
    await query.answer()

    _, action, key = (query.data or "::").split(":", 2)
    entry = _pending_entries.pop(key, None)
    if entry is None:
        await query.edit_message_text(query.message.text + "\n\n⏳ Expired, send it again.")
        return
    if action != "save":
        await query.edit_message_text(query.message.text + "\n\n❌ Cancelled.")
        return

    try:
        saved = await save_entry(entry)
    except EntrySaveError as exc:
        await query.edit_message_text(query.message.text + "\n\n⚠️ Not saved: %s" % exc)
        return
    ids = ", ".join("#%d" % tx["id"] for tx in saved)
    await query.edit_message_text(query.message.text + "\n\n✅ Saved (%s)." % ids)


# ---------------------------------------------------------------------------
# Registration helper
# ---------------------------------------------------------------------------

def _owner_only():
    """Only the owner's chat may use the bot: it shows bank data and spends AI credit."""
    if not config.TELEGRAM_CHAT_ID:
        logger.warning("TELEGRAM_CHAT_ID not set -- bot answers everyone")
        return filters.ALL
    return filters.Chat(chat_id=int(config.TELEGRAM_CHAT_ID))


def register_handlers(application):
    """Add all handlers to a ``telegram.ext.Application``."""
    owner = _owner_only()
    application.add_handler(CommandHandler("start", start_command, filters=owner))
    application.add_handler(CommandHandler("uncategorized", uncategorized_command, filters=owner))
    # Callback queries can't take a message filter; _owner_query checks the
    # chat for both callbacks.
    application.add_handler(CallbackQueryHandler(_owner_query(ai_entry_callback), pattern=r"^ai:"))
    application.add_handler(CallbackQueryHandler(_owner_query(category_callback), pattern=r"^cat:"))
    application.add_handler(
        MessageHandler(owner & filters.TEXT & ~filters.COMMAND, text_message)
    )


def _owner_query(callback):
    """Wrap a callback-query handler so it ignores everyone but the owner."""

    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat = update.effective_chat
        if config.TELEGRAM_CHAT_ID and (chat is None or str(chat.id) != str(config.TELEGRAM_CHAT_ID)):
            await update.callback_query.answer()
            return
        await callback(update, context)

    return wrapper
