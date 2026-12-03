"""Send Telegram messages for new transactions."""

from __future__ import annotations

import calendar
import logging
from datetime import date, datetime
from typing import Any, Dict, Optional, Tuple

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from backend.services import bot_messages, budgets

logger = logging.getLogger(__name__)


# Quick-pick buttons: debits get expense categories, credits get income ones.
# "Transfer" is for own-card moves the automatic matching missed; "Other"
# asks for a custom category as free text and must stay last.
EXPENSE_CATEGORIES = [
    "Food & Cafes",
    "Groceries",
    "Transport",
    "Taxi",
    "Shopping",
    "Bills & Utilities",
    "Mobile & Internet",
    "Subscriptions",
    "Health",
    "Education",
    "Entertainment",
    "Gifts & Charity",
    "Rent",
    "Cash withdrawal",
    "Lent money",
    "Debt repayment",
    "Transfer",
    "Other",
]

INCOME_CATEGORIES = [
    "Salary",
    "Freelance",
    "Business",
    "Cashback",
    "Refund",
    "Gift",
    "Borrowed money",
    "Debt returned",
    "Sale",
    "Transfer",
    "Other",
]


def build_keyboard(tx_id: int, tx_type: str) -> InlineKeyboardMarkup:
    """Build an inline keyboard with one button per category.

    Callback data format: ``cat:<tx_id>:<category>``
    """
    categories = INCOME_CATEGORIES if tx_type == "credit" else EXPENSE_CATEGORIES
    buttons = []
    row = []
    for cat in categories:
        row.append(
            InlineKeyboardButton(cat, callback_data="cat:%d:%s" % (tx_id, cat))
        )
        # Two buttons per row
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    return InlineKeyboardMarkup(buttons)


def _format_amount(amount: float) -> str:
    """Format a float amount with thousand separators and 2 decimals."""
    return "{:,.2f}".format(amount)


# Callback data of the single button under an automatically filed
# transaction (backend/services/auto_category.py); handlers.py then shows
# the full keyboard.
CHANGE_CATEGORY_PREFIX = "chg:"
# What follows the header of an automatically filed transaction's message.
FILED_AS_MARKER = "\n\nFiled as:"


def change_category_keyboard(tx_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("Change category", callback_data="%s%d" % (CHANGE_CATEGORY_PREFIX, tx_id))
    ]])


def _transaction_header(tx: Dict[str, Any]) -> str:
    """First lines of the "New transaction!" message.

    backend/services/bot_messages.py reads the amount and time back out of
    them, so their format must not change.
    """
    tx_type = tx.get("type", "")
    sign = "-" if tx_type == "debit" else "+"
    emoji = "\u2796" if tx_type == "debit" else "\u2795"  # heavy minus / plus

    return (
        "\U0001f4b0 New transaction!\n"
        "{emoji} {sign}{amount} {currency}\n"
        "\U0001f4cd {merchant}\n"
        "\U0001f553 {timestamp}"
    ).format(
        emoji=emoji,
        sign=sign,
        amount=_format_amount(tx["amount"]),
        currency=tx.get("currency", "UZS"),
        merchant=tx.get("merchant") or "Unknown",
        timestamp=tx.get("timestamp", ""),
    )


async def _send_about_transaction(
    bot,
    chat_id: str,
    tx_id: int,
    text: str,
    keyboard: InlineKeyboardMarkup,
) -> None:
    message = await bot.send_message(
        chat_id=int(chat_id),
        text=text,
        reply_markup=keyboard,
    )
    # So a reply ("split with Ali and Temur") knows which transaction it is about.
    try:
        await bot_messages.remember(message.chat_id, message.message_id, tx_id)
    except Exception:
        logger.exception("Could not remember message for tx %s", tx_id)


async def send_transaction_notification(
    bot,
    chat_id: str,
    transaction: Dict[str, Any],
) -> None:
    """Send a formatted transaction message with category buttons."""
    tx = transaction
    # category_callback in handlers.py splits on "\nSelect category:".
    text = _transaction_header(tx) + "\n\nSelect category:"
    await _send_about_transaction(bot, chat_id, tx["id"], text, build_keyboard(tx["id"], tx.get("type", "")))


async def send_auto_categorized_notification(
    bot,
    chat_id: str,
    transaction: Dict[str, Any],
    category: str,
) -> None:
    """Tell the user a transaction was filed by its merchant's history.

    One button reopens the full category keyboard if the guess is wrong.
    """
    tx = transaction
    text = _transaction_header(tx) + "%s %s, like the last times here." % (FILED_AS_MARKER, category)
    await _send_about_transaction(bot, chat_id, tx["id"], text, change_category_keyboard(tx["id"]))


async def send_transfer_notification(
    bot,
    chat_id: str,
    transaction: Dict[str, Any],
    other_leg: Dict[str, Any],
) -> None:
    """Tell the user a move between their own cards was recognised.

    No category buttons: a transfer is neither spending nor income.
    """
    debit, credit = (
        (transaction, other_leg) if transaction["type"] == "debit" else (other_leg, transaction)
    )
    text = (
        "↔️ Transfer between your cards\n"
        "{amount} {currency}\n"
        "{source} → {destination}\n"
        "\U0001f553 {timestamp}\n"
        "\nNot counted as spending or income."
    ).format(
        amount=_format_amount(transaction["amount"]),
        currency=transaction.get("currency", "UZS"),
        source=debit.get("card") or "?",
        destination=credit.get("card") or "?",
        timestamp=transaction.get("timestamp", ""),
    )
    await bot.send_message(chat_id=int(chat_id), text=text)


# ---------------------------------------------------------------------------
# Budget alerts (backend/services/budgets.py)
# ---------------------------------------------------------------------------

def _whole(amount: float) -> str:
    return "{:,.0f}".format(amount)


def _budget_alert_text(category: str, level: int, row: Dict[str, Any], today: date) -> str:
    limit = "%s UZS budget" % _whole(row["limit"])
    if level >= 100:
        return "%s: over the %s (%s spent)." % (category, limit, _whole(row["spent"]))
    days_left = calendar.monthrange(today.year, today.month)[1] - today.day
    if days_left == 0:
        left = "Last day of the month."
    else:
        left = "%d %s left in the month." % (days_left, "day" if days_left == 1 else "days")
    return "%s: %d%% of the %s used (%s). %s" % (
        category, int(row["used"] * 100), limit, _whole(row["spent"]), left,
    )


async def send_budget_alerts(bot, chat_id: str, today: Optional[date] = None) -> int:
    """Warn about budgets of the current Tashkent month that reached 80% or 100%.

    One message per category: when one payment crosses both levels only the
    "over" message goes out (both are recorded). Returns the messages sent.
    """
    # ai_entry imports this module for its category lists.
    from backend.services.ai_entry import TASHKENT

    today = today or datetime.now(TASHKENT).date()
    latest = {}  # type: Dict[str, Tuple[int, Dict[str, Any]]]
    for category, level, row in await budgets.due_alerts(today.year, today.month, today):
        if category not in latest or level > latest[category][0]:
            latest[category] = (level, row)
    for category, (level, row) in latest.items():
        await bot.send_message(chat_id=int(chat_id), text=_budget_alert_text(category, level, row, today))
    return len(latest)


async def send_budget_alerts_safely(bot, chat_id) -> int:
    """send_budget_alerts for callers whose own job must not fail because of it."""
    if bot is None or not chat_id:
        return 0
    try:
        return await send_budget_alerts(bot, chat_id)
    except Exception:
        logger.exception("Could not send budget alerts")
        return 0
