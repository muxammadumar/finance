"""Telegram bot command and callback handlers.

Messages that need bold or a folded quote are sent with parse_mode="HTML";
every dynamic string in them goes through fmt.esc. Short replies (errors,
"Filed under ...") are plain text. Wording rules: short, plain words, no
emoji, amounts and dates through backend/bot/fmt.py.
"""

from __future__ import annotations

import logging
import os
import secrets
import tempfile
from datetime import datetime, timedelta
from typing import Dict, Optional, Tuple

from telegram import BotCommand, Update, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
)

from backend import config
from backend.services import transactions as svc
from backend.bot.fmt import HTML, button, esc
from backend.bot.notifications import (
    build_keyboard,
    send_budget_alerts_safely,
    send_transaction_notification,
    transaction_text,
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

START_TEXT = (
    "I track your money.\n"
    "\n"
    "Card payments arrive here by themselves: tap a category.\n"
    "Cash and anything else: just type or say it.\n"
    "Reply to a payment to split it or mark a debt.\n"
    "\n"
    "<blockquote expandable>spent 20$ cash on dinner\n"
    "changed 100$ to 1.2m sum\n"
    "withdrew 500k from uzcard\n"
    "Ali owes me 100k\n"
    "Reply: split with Ali and Temur\n"
    "Reply: Ali 150k, Temur 100k\n"
    "Reply: Ali paid this back</blockquote>\n"
    "\n"
    "/month /week /balance /debts /uncategorized"
)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start: what the bot does, with examples folded away."""
    await update.message.reply_text(START_TEXT, parse_mode=HTML)


# ---------------------------------------------------------------------------
# /uncategorized
# ---------------------------------------------------------------------------

# Sent at once; more would flood the chat.
UNCATEGORIZED_BATCH = 10
GONE = "That transaction no longer exists"


async def uncategorized_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show the list of uncategorized transactions with category buttons."""
    rows = await svc.get_uncategorized()
    if not rows:
        await update.message.reply_text("Nothing left to file")
        return

    for tx in rows[:UNCATEGORIZED_BATCH]:
        await send_transaction_notification(
            context.bot, str(update.effective_chat.id), tx
        )

    if len(rows) > UNCATEGORIZED_BATCH:
        await update.message.reply_text(
            "%d more. Send /uncategorized again after these" % (len(rows) - UNCATEGORIZED_BATCH)
        )


# ---------------------------------------------------------------------------
# Inline-keyboard callback: quick category pick
# ---------------------------------------------------------------------------

async def category_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle inline keyboard button presses.

    Callback data format: ``cat:<tx_id>:<category>``. The message is rebuilt
    from the transaction in the database, so a message in any earlier
    format works the same.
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
        tx = await svc.get_transaction(tx_id)
        if tx is None:
            await query.edit_message_text(text=GONE)
            return
        _pending_custom_category[update.effective_chat.id] = tx_id
        await query.edit_message_text(
            text=transaction_text(tx) + "\nType the category name", parse_mode=HTML
        )
        return

    tx = await svc.set_category(tx_id, category)
    if tx is None:
        await query.edit_message_text(text=GONE)
        return

    await query.edit_message_text(
        text="%s\n%s ✓" % (transaction_text(tx), esc(category)), parse_mode=HTML
    )
    await send_budget_alerts_safely(getattr(context, "bot", None), update.effective_chat.id)


async def change_category_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """"Change category" under an automatically filed transaction.

    Callback data format: ``chg:<tx_id>``. Shows the transaction with the
    full keyboard again; category_callback then handles the pick.
    """
    query = update.callback_query
    await query.answer()

    try:
        tx_id = int((query.data or "").split(":", 1)[1])
    except (ValueError, IndexError):
        return

    tx = await svc.get_transaction(tx_id)
    if tx is None:
        await query.edit_message_text(text=GONE)
        return

    await query.edit_message_text(
        text=transaction_text(tx),
        parse_mode=HTML,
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
        await update.message.reply_text("Type a category name")
        _pending_custom_category[chat_id] = tx_id
        return

    tx = await svc.set_category(tx_id, category)
    if tx is None:
        await update.message.reply_text(GONE)
        return

    await update.message.reply_text("Filed under %s ✓" % category)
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
        await update.message.reply_text(str(exc))
        return

    key = secrets.token_hex(_ENTRY_KEY_BYTES)
    _pending_entries[key] = entry
    await update.message.reply_text(
        describe_entry(entry, accounts), parse_mode=HTML, reply_markup=_save_cancel("ai", key)
    )


def _save_cancel(prefix: str, key: str) -> InlineKeyboardMarkup:
    """Save (green) and Cancel (red) under a proposal; ``<prefix>:save|cancel:<key>``."""
    return InlineKeyboardMarkup([[
        button("Save", "%s:save:%s" % (prefix, key), style="success"),
        button("Cancel", "%s:cancel:%s" % (prefix, key), style="danger"),
    ]])


async def _set_status(query, status: str) -> None:
    """Append a status line ("Saved ✓") to a proposal, keeping its formatting.

    *status* must already be HTML-escaped. A message sent as plain text has
    no tags, so its text_html is just its escaped text.
    """
    message = query.message
    current = getattr(message, "text_html", None)
    if current is None:
        current = esc(message.text or "")
    await query.edit_message_text(text="%s\n%s" % (current, status), parse_mode=HTML)


async def voice_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Voice note -> text (Whisper) -> the same flow as a typed entry."""
    voice = update.message.voice or update.message.audio
    if voice is None:
        return
    duration = voice.duration or 0
    seconds = duration.total_seconds() if hasattr(duration, "total_seconds") else duration
    if not is_acceptable_length(seconds):
        await update.message.reply_text(
            "Voice messages can be up to %d seconds" % MAX_VOICE_SECONDS
        )
        return

    status = await update.message.reply_text("Listening…")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "voice")
        tg_file = await voice.get_file()
        await tg_file.download_to_drive(path)
        try:
            text = await transcribe(path)
        except SpeechError as exc:
            await status.edit_text(str(exc))
            return
    await status.edit_text("Heard: %s" % text)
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


SAVED = "Saved ✓"
CANCELLED = "Cancelled"

# Reply actions waiting for confirmation: key -> (transaction id, action).
_pending_replies = {}  # type: Dict[str, Tuple[int, ReplyAction]]


async def _propose_reply_action(update: Update, tx_id: int, text: str) -> None:
    tx = await svc.get_transaction(tx_id)
    if tx is None:
        await update.message.reply_text(GONE)
        return
    try:
        action = await parse_reply(text, tx, config.OPENROUTER_API_KEY, config.OPENROUTER_MODEL)
    except AIEntryError as exc:
        await update.message.reply_text(str(exc))
        return

    key = secrets.token_hex(_ENTRY_KEY_BYTES)
    _pending_replies[key] = (tx_id, action)
    await update.message.reply_text(
        describe_reply(action, tx), parse_mode=HTML, reply_markup=_save_cancel("rp", key)
    )


async def reply_action_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Save / Cancel under a proposed split or debt marking."""
    query = update.callback_query
    await query.answer()

    _, choice, key = (query.data or "::").split(":", 2)
    pending = _pending_replies.pop(key, None)
    if pending is None:
        await _set_status(query, "Expired. Reply again")
        return
    if choice != "save":
        await _set_status(query, CANCELLED)
        return

    tx_id, action = pending
    try:
        if action.action == "split":
            await debts.split_transaction(tx_id, action.shares)
        else:
            await debts.record_debt_payment(tx_id, action.person, action.debt_type)
    except debts.DebtError as exc:
        await _set_status(query, "Not saved: %s" % esc(exc))
        return
    await _set_status(query, SAVED)


async def ai_entry_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle the Save / Cancel buttons under a proposed typed entry."""
    query = update.callback_query
    await query.answer()

    _, action, key = (query.data or "::").split(":", 2)
    entry = _pending_entries.pop(key, None)
    if entry is None:
        await _set_status(query, "Expired. Send it again")
        return
    if action != "save":
        await _set_status(query, CANCELLED)
        return

    try:
        saved = await save_entry(entry)
    except EntrySaveError as exc:
        await _set_status(query, "Not saved: %s" % esc(exc))
        return
    await _set_status(query, SAVED)
    if not saved:
        return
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
            await update.message.reply_text("Use /month or /month 2026-11")
            return
        year, month = chosen.year, chosen.month
    report = await reports.month_report(year, month)
    await update.message.reply_text(format_month(year, month, report), parse_mode=HTML)


async def balance_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = await reports.balances(get_accounts())
    await update.message.reply_text(format_balances(rows, _today()))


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
            await update.message.reply_text("Use /week or /week last")
            return
        monday, days = monday - timedelta(days=weekly.DAYS_IN_WEEK), weekly.DAYS_IN_WEEK
    report = await weekly.week_report(monday, days)
    await update.message.reply_text(format_week(report, today), parse_mode=HTML)


# Shown in Telegram's command menu (set at startup in backend/main.py).
BOT_COMMANDS = [
    BotCommand("month", "This month"),
    BotCommand("balance", "Balances"),
    BotCommand("week", "This week"),
    BotCommand("debts", "Debts"),
    BotCommand("uncategorized", "Payments to file"),
    BotCommand("start", "How it works"),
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
