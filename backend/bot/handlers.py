"""Telegram bot command and callback handlers."""

from __future__ import annotations

import logging
import os
import secrets
import tempfile
from datetime import datetime, timedelta
from typing import Dict, Optional, Tuple

from telegram import BotCommand, Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
)

from backend import config
from backend.services import transactions as svc
from backend.bot.notifications import (
    FILED_AS_MARKER,
    build_keyboard,
    send_budget_alerts_safely,
    send_transaction_notification,
)
from backend.bot.report_text import format_balances, format_debts, format_month, format_week
from backend.services import reports, weekly
from backend.services.accounts import get_accounts
from backend.services import bot_messages, debts
from backend.services.ai_entry import (
    TASHKENT,
    AIEntryError,
    Entry,
    ReplyAction,
    describe_entry,
    describe_reply,
    parse_reply,
    parse_text,
)
from backend.services.manual_entry import EntrySaveError, save_entry
from backend.services.speech import MAX_VOICE_SECONDS, SpeechError, is_acceptable_length, transcribe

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
        "/month - income and spending this month (/month 2026-11 for another)\n"
        "/balance - balances of cards and cash\n"
        "/week - this week so far (/week last for the previous one)\n"
        "/debts - money owed to you and by you\n"
        "/uncategorized - show transactions needing a category\n\n"
        "Bank transactions arrive here by themselves with category "
        "buttons. Cash and other things you can just type, e.g.:\n"
        "- spent 20$ cash on dinner\n"
        "- changed 100$ to 1.2m sum\n"
        "- withdrew 500k from uzcard\n"
        "- Ali paid back 200k\n"
        "- Javohir owes me 100k\n"
        "I'll show what I understood and save it once you confirm.\n\n"
        "Reply to a transaction message to act on it, e.g.:\n"
        "- split with Ali, Temur and Javohir\n"
        "- Ali 150k, Temur 100k\n"
        "- Javohir paid this back\n"
        "Voice messages work too."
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

    tx = await svc.set_category(tx_id, category)
    if tx is None:
        await query.edit_message_text(text="Transaction not found.")
        return

    await query.edit_message_text(
        text=query.message.text.rsplit("\nSelect category:", 1)[0]
        + "\n\nCategorized as: %s" % category
    )
    await send_budget_alerts_safely(getattr(context, "bot", None), update.effective_chat.id)


async def change_category_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """"Change category" under an automatically filed transaction.

    Callback data format: ``chg:<tx_id>``. Turns the message back into the
    usual "Select category:" one; category_callback then handles the pick.
    """
    query = update.callback_query
    await query.answer()

    try:
        tx_id = int((query.data or "").split(":", 1)[1])
    except (ValueError, IndexError):
        return

    tx = await svc.get_transaction(tx_id)
    if tx is None:
        await query.edit_message_text(text="Transaction not found.")
        return

    header = (query.message.text or "").split(FILED_AS_MARKER, 1)[0]
    await query.edit_message_text(
        text=header + "\n\nSelect category:",
        reply_markup=build_keyboard(tx_id, tx["type"]),
    )


# ---------------------------------------------------------------------------
# Free-text messages: custom category input
# ---------------------------------------------------------------------------

async def text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle plain text messages as custom category names."""
    chat_id = update.effective_chat.id
    tx_id = _pending_custom_category.pop(chat_id, None)  # type: Optional[int]

    if tx_id is None:
        # A reply to a transaction message acts on that transaction;
        # anything else is read as a new money record.
        await _route_free_text(update, update.message.text)
        return

    category = update.message.text.strip()
    if not category:
        await update.message.reply_text("Category cannot be empty. Try again:")
        _pending_custom_category[chat_id] = tx_id
        return

    tx = await svc.set_category(tx_id, category)
    if tx is None:
        await update.message.reply_text("Transaction not found.")
        return

    await update.message.reply_text(
        "Transaction #%d categorized as: %s" % (tx_id, category)
    )
    await send_budget_alerts_safely(getattr(context, "bot", None), chat_id)


# ---------------------------------------------------------------------------
# Typed entries: "spent 20$ cash on dinner" -> AI -> confirm -> save
# ---------------------------------------------------------------------------

# Entries waiting for the user's confirmation, by short random key. Lost on
# restart, which only means the user sends the text again.
_pending_entries = {}  # type: Dict[str, Entry]
_ENTRY_KEY_BYTES = 4


async def _propose_typed_entry(update: Update, text: str) -> None:
    accounts = get_accounts()
    try:
        entry = await parse_text(
            text,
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


async def voice_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Voice note -> text (Whisper) -> the same flow as a typed entry."""
    voice = update.message.voice or update.message.audio
    if voice is None:
        return
    duration = voice.duration or 0
    seconds = duration.total_seconds() if hasattr(duration, "total_seconds") else duration
    if not is_acceptable_length(seconds):
        await update.message.reply_text(
            "\U0001f399 Voice messages up to %d seconds, please." % MAX_VOICE_SECONDS
        )
        return

    status = await update.message.reply_text("\U0001f399 Listening…")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "voice")
        tg_file = await voice.get_file()
        await tg_file.download_to_drive(path)
        try:
            text = await transcribe(path)
        except SpeechError as exc:
            await status.edit_text("\U0001f399 %s" % exc)
            return
    await status.edit_text("\U0001f399 Heard: %s" % text)
    await _route_free_text(update, text)


async def _route_free_text(update: Update, text: str) -> None:
    """A reply to a transaction message acts on it; otherwise it's a new entry."""
    replied = update.message.reply_to_message
    if replied is not None:
        tx_id = await bot_messages.find_transaction(
            replied.chat_id, replied.message_id, replied.text or ""
        )
        if tx_id is not None:
            await _propose_reply_action(update, tx_id, text)
            return
    await _propose_typed_entry(update, text)


# Reply actions waiting for confirmation: key -> (transaction id, action).
_pending_replies = {}  # type: Dict[str, Tuple[int, ReplyAction]]


async def _propose_reply_action(update: Update, tx_id: int, text: str) -> None:
    tx = await svc.get_transaction(tx_id)
    if tx is None:
        await update.message.reply_text("That transaction no longer exists.")
        return
    try:
        action = await parse_reply(text, tx, config.OPENROUTER_API_KEY, config.OPENROUTER_MODEL)
    except AIEntryError as exc:
        await update.message.reply_text("\U0001f914 %s" % exc)
        return

    key = secrets.token_hex(_ENTRY_KEY_BYTES)
    _pending_replies[key] = (tx_id, action)
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Save", callback_data="rp:save:%s" % key),
        InlineKeyboardButton("❌ Cancel", callback_data="rp:cancel:%s" % key),
    ]])
    await update.message.reply_text(describe_reply(action, tx), reply_markup=keyboard)


async def reply_action_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Save / Cancel under a proposed split or debt marking."""
    query = update.callback_query
    await query.answer()

    _, choice, key = (query.data or "::").split(":", 2)
    pending = _pending_replies.pop(key, None)
    if pending is None:
        await query.edit_message_text(query.message.text + "\n\n⏳ Expired, reply again.")
        return
    if choice != "save":
        await query.edit_message_text(query.message.text + "\n\n❌ Cancelled.")
        return

    tx_id, action = pending
    try:
        if action.action == "split":
            await debts.split_transaction(tx_id, action.shares)
        else:
            await debts.record_debt_payment(tx_id, action.person, action.debt_type)
    except debts.DebtError as exc:
        await query.edit_message_text(query.message.text + "\n\n⚠️ Not saved: %s" % exc)
        return
    await query.edit_message_text(query.message.text + "\n\n✅ Saved. /debts to see all.")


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
    if not saved:
        await query.edit_message_text(query.message.text + "\n\n✅ Saved. /debts to see all.")
        return
    ids = ", ".join("#%d" % tx["id"] for tx in saved)
    await query.edit_message_text(query.message.text + "\n\n✅ Saved (%s)." % ids)
    # Replying to this message (e.g. "split with Ali") then acts on the entry.
    await bot_messages.remember(query.message.chat_id, query.message.message_id, saved[0]["id"])


# ---------------------------------------------------------------------------
# Reports: /month [YYYY-MM], /balance, /debts
# ---------------------------------------------------------------------------

async def month_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Income and spending per category; this month or /month YYYY-MM."""
    now = datetime.now(TASHKENT)
    year, month = now.year, now.month
    if context.args:
        try:
            chosen = datetime.strptime(context.args[0], "%Y-%m")
        except ValueError:
            await update.message.reply_text("Usage: /month or /month 2026-11")
            return
        year, month = chosen.year, chosen.month
    report = await reports.month_report(year, month)
    await update.message.reply_text(format_month(year, month, report))


async def balance_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = await reports.balances(get_accounts())
    await update.message.reply_text(format_balances(rows))


async def debts_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(format_debts(await debts.person_balances()))


def _today():
    return datetime.now(TASHKENT).date()


async def week_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """This week so far (Monday to today), or /week last for the previous whole week."""
    today = _today()
    monday, _ = weekly.week_bounds(today)
    days = today.weekday() + 1
    if context.args:
        if context.args[0].lower() != "last":
            await update.message.reply_text("Usage: /week or /week last")
            return
        monday, days = monday - timedelta(days=weekly.DAYS_IN_WEEK), weekly.DAYS_IN_WEEK
    await update.message.reply_text(format_week(await weekly.week_report(monday, days)))


# Shown in Telegram's command menu (set at startup in backend/main.py).
BOT_COMMANDS = [
    BotCommand("month", "Income and spending this month (or /month 2026-11)"),
    BotCommand("balance", "Balances of cards and cash"),
    BotCommand("week", "This week's spending (or /week last)"),
    BotCommand("debts", "Money owed to you and by you"),
    BotCommand("uncategorized", "Transactions still needing a category"),
    BotCommand("start", "How to use the bot"),
]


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
    application.add_handler(CommandHandler("month", month_command, filters=owner))
    application.add_handler(CommandHandler("balance", balance_command, filters=owner))
    application.add_handler(CommandHandler("debts", debts_command, filters=owner))
    application.add_handler(CommandHandler("week", week_command, filters=owner))
    # Callback queries can't take a message filter; _owner_query checks the
    # chat for both callbacks.
    application.add_handler(CallbackQueryHandler(_owner_query(ai_entry_callback), pattern=r"^ai:"))
    application.add_handler(CallbackQueryHandler(_owner_query(reply_action_callback), pattern=r"^rp:"))
    application.add_handler(CallbackQueryHandler(_owner_query(category_callback), pattern=r"^cat:"))
    application.add_handler(CallbackQueryHandler(_owner_query(change_category_callback), pattern=r"^chg:"))
    application.add_handler(
        MessageHandler(owner & filters.TEXT & ~filters.COMMAND, text_message)
    )
    application.add_handler(
        MessageHandler(owner & (filters.VOICE | filters.AUDIO), voice_message)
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
