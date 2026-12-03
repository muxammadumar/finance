"""How the bot writes amounts, dates and HTML, in one place.

Every message should read the same way: "45,000 UZS" without ".00", "$20"
for dollars, a real minus sign for money out, and dates relative to today in
Tashkent ("Today 13:20", "2 Dec"). Messages sent with parse_mode="HTML" run
every dynamic string (merchant, category, person, note) through esc(), so a
merchant like "A&B <x>" cannot break them.

This module imports nothing from the rest of the app, so services can use
it without an import cycle.
"""

from __future__ import annotations

import calendar
import html
from datetime import date, datetime
from typing import Any, Dict, Iterable, Optional, Union
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton
from telegram.constants import ParseMode

TASHKENT = ZoneInfo("Asia/Tashkent")
HTML = ParseMode.HTML
MINUS = "−"
_CENTS = 100
_TIMESTAMP_LENGTH = len("YYYY-MM-DD HH:MM")
_TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M"

DateLike = Union[date, datetime, str]


def number(amount: float) -> str:
    """1500000 -> "1,500,000"; decimals only when there are real ones."""
    cents = int(round(abs(amount) * _CENTS))
    whole, fraction = divmod(cents, _CENTS)
    text = "{:,}".format(whole) if fraction == 0 else "{:,}.{:02d}".format(whole, fraction)
    return MINUS + text if cents and amount < 0 else text


def money(amount: float, currency: str) -> str:
    """"45,000 UZS", "$20.50"; a negative amount gets the real minus sign."""
    text = number(amount)
    if currency != "USD":
        return "%s %s" % (text, currency)
    if text.startswith(MINUS):
        return MINUS + "$" + text[len(MINUS):]
    return "$" + text


def signed(tx: Dict[str, Any]) -> str:
    """"−45,000 UZS" for money out (debit), "+45,000 UZS" for money in."""
    sign = MINUS if tx.get("type") == "debit" else "+"
    return sign + money(abs(tx["amount"]), tx.get("currency") or "UZS")


def _local_now(now: Optional[datetime]) -> datetime:
    if now is None:
        return datetime.now(TASHKENT)
    return now.astimezone(TASHKENT) if now.tzinfo else now


def _as_date(value: DateLike) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:len("YYYY-MM-DD")])


def day(value: DateLike, today: Optional[DateLike] = None) -> str:
    """"2 Dec"; the year only when it is not *today*'s year."""
    moment = _as_date(value)
    this_year = _as_date(today).year if today is not None else _local_now(None).year
    text = "%d %s" % (moment.day, calendar.month_abbr[moment.month])
    return text if moment.year == this_year else "%s %d" % (text, moment.year)


def when(timestamp: Union[str, datetime], now: Optional[datetime] = None) -> str:
    """"Today 13:20", "Yesterday 13:20" or "2 Dec 13:20" for a Tashkent time.

    Timestamps are stored as Tashkent wall-clock time ("YYYY-MM-DD HH:MM");
    anything unreadable is returned as it is.
    """
    if isinstance(timestamp, datetime):
        moment = timestamp
    else:
        try:
            moment = datetime.strptime(str(timestamp)[:_TIMESTAMP_LENGTH], _TIMESTAMP_FORMAT)
        except ValueError:
            return str(timestamp)
    today = _local_now(now).date()
    days_ago = (today - moment.date()).days
    if days_ago == 0:
        label = "Today"
    elif days_ago == 1:
        label = "Yesterday"
    else:
        label = day(moment, today)
    return "%s %s" % (label, moment.strftime("%H:%M"))


def esc(text: Optional[Any]) -> str:
    """Escape a dynamic string for an HTML message (quotes need no escaping)."""
    return html.escape("" if text is None else str(text), quote=False)


def fold(lines: Iterable[str]) -> str:
    """An expandable quote: Telegram shows about three lines, the rest on tap.

    The lines must already be escaped.
    """
    return "<blockquote expandable>%s</blockquote>" % "\n".join(lines)


def button(text: str, callback_data: str, style: Optional[str] = None) -> InlineKeyboardButton:
    """An inline button, optionally coloured ("success", "danger", "primary").

    Bot API 9.4 added ``style``; python-telegram-bot 22.5 has no parameter
    for it yet, so it goes through api_kwargs, which every version sends.
    """
    if style is None:
        return InlineKeyboardButton(text, callback_data=callback_data)
    return InlineKeyboardButton(text, callback_data=callback_data, api_kwargs={"style": style})
