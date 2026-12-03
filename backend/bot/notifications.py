"""Send Telegram messages for new transactions."""

from __future__ import annotations

import logging
from typing import Any, Dict

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from backend.services import bot_messages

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
