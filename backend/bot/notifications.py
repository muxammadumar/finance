"""Send Telegram messages for new transactions and budget alerts.

A transaction message is two lines, the amount in bold and the time below;
what happened next (the category, "as usual") is a third line. The text is
HTML, so every name from the bank or the user goes through fmt.esc.
"""

from __future__ import annotations

import calendar
import logging
from datetime import date, datetime
from typing import Any, Dict, Optional, Tuple

from telegram import InlineKeyboardMarkup

from backend.bot.fmt import HTML, button, esc, money, signed, when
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
        row.append(button(cat, "cat:%d:%s" % (tx_id, cat)))
        # Two buttons per row
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    return InlineKeyboardMarkup(buttons)


# Callback data of the single button under an automatically filed
# transaction (backend/services/auto_category.py); handlers.py then shows
# the full keyboard.
CHANGE_CATEGORY_PREFIX = "chg:"


def change_category_keyboard(tx_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[button("Change category", "%s%d" % (CHANGE_CATEGORY_PREFIX, tx_id))]])


def transaction_text(tx: Dict[str, Any], now: Optional[datetime] = None) -> str:
    """"<b>−45,000 UZS</b> · CAFE" and "Today 13:20" (HTML).

    The category buttons rebuild the message from this and the database,
    never from the old text, so earlier formats keep working.
    """
    head = "<b>%s</b>" % esc(signed(tx))
    if tx.get("merchant"):
        head += " · %s" % esc(tx["merchant"])
    return "%s\n%s" % (head, esc(when(tx.get("timestamp", ""), now)))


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
        parse_mode=HTML,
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
    now: Optional[datetime] = None,
) -> None:
    """Send a transaction message with category buttons."""
    tx = transaction
    await _send_about_transaction(
        bot, chat_id, tx["id"], transaction_text(tx, now), build_keyboard(tx["id"], tx.get("type", ""))
    )


async def send_auto_categorized_notification(
    bot,
    chat_id: str,
    transaction: Dict[str, Any],
    category: str,
    now: Optional[datetime] = None,
) -> None:
    """Tell the user a transaction was filed by its merchant's history.

    One button reopens the full category keyboard if the guess is wrong.
    """
    tx = transaction
    text = "%s\n%s, as usual" % (transaction_text(tx, now), esc(category))
    await _send_about_transaction(bot, chat_id, tx["id"], text, change_category_keyboard(tx["id"]))


async def send_transfer_notification(
    bot,
    chat_id: str,
    transaction: Dict[str, Any],
    other_leg: Dict[str, Any],
    now: Optional[datetime] = None,
) -> None:
    """Tell the user a move between their own cards was recognised.

    No category buttons: a transfer is neither spending nor income.
    """
    debit, credit = (
        (transaction, other_leg) if transaction["type"] == "debit" else (other_leg, transaction)
    )
    text = "<b>Moved %s</b> · %s → %s\n%s · not counted as spending" % (
        esc(money(transaction["amount"], transaction.get("currency") or "UZS")),
        esc(debit.get("card") or "?"),
        esc(credit.get("card") or "?"),
        esc(when(transaction.get("timestamp", ""), now)),
    )
    await bot.send_message(chat_id=int(chat_id), text=text, parse_mode=HTML)


# ---------------------------------------------------------------------------
# Budget alerts (backend/services/budgets.py)
# ---------------------------------------------------------------------------

def _budget_alert_text(category: str, level: int, row: Dict[str, Any], today: date) -> str:
    """Plain text (no HTML), so the category needs no escaping."""
    over = row["spent"] - row["limit"]
    if level >= 100:
        if over <= 0:
            return "%s budget used up" % category
        return "%s budget passed by %s" % (category, money(over, "UZS"))
    days_left = calendar.monthrange(today.year, today.month)[1] - today.day
    if days_left == 0:
        to_go = "last day of the month"
    else:
        to_go = "%d %s to go" % (days_left, "day" if days_left == 1 else "days")
    return "%s budget: %d%% used, %s left, %s" % (
        category, int(row["used"] * 100), money(-over, "UZS"), to_go,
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
