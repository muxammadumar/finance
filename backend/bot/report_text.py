"""Telegram message text for the /month, /week, /balance and /debts reports.

/month and /week are HTML (a bold headline figure, category lists folded
into an expandable quote), so every category and merchant goes through
fmt.esc. /balance and /debts are plain text. Currencies are never added
together: each gets its own figures.
"""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any, Dict, List, Optional

from backend.bot.fmt import day, esc, fold, money, number
from backend.services.accounts import is_card


# ---------------------------------------------------------------------------
# /month
# ---------------------------------------------------------------------------

def _month_block(currency: str, section: Dict[str, Any]) -> List[str]:
    spent, income = section["expense_total"], section["income_total"]
    line = "Spent <b>%s</b>" % esc(money(spent, currency))
    if income:
        left = income - spent
        line += " · income %s · %s %s" % (
            number(income), "left" if left >= 0 else "over by", number(abs(left)))
    details = ["%s %s" % (esc(cat), number(total)) for cat, total in section["expense"]]
    if section["income"]:
        details.append("Income: " + " · ".join(
            "%s %s" % (esc(cat), number(total)) for cat, total in section["income"]))
    return [line, fold(details)] if details else [line]


def format_month(year: int, month: int, report: Dict[str, Dict[str, Any]]) -> str:
    title = "<b>%s %d</b>" % (calendar.month_name[month], year)
    if not report:
        return title + ": nothing yet"

    lines = [title]
    for currency, section in sorted(report.items(), key=lambda item: (item[0] != "UZS", item[0])):
        lines.append("")
        lines.extend(_month_block(currency, section))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# /week and the Sunday summary
# ---------------------------------------------------------------------------

def _span(start: str, end: str, today: date) -> str:
    """"30 Nov – 6 Dec"; years shown when the week crosses one or is not this year's."""
    if start[:4] != end[:4]:
        return "%s %s – %s %s" % (day(start, start), start[:4], day(end, end), end[:4])
    return "%s – %s" % (day(start, end), day(end, today))


def _change(spending: float, previous: Optional[float], whole_week: bool) -> Optional[str]:
    """"12% less than the week before"; None when there is nothing to compare with."""
    if not previous:
        return None
    than = "the week before" if whole_week else "the same days last week"
    percent = int(round(abs(spending - previous) / previous * 100))
    if percent == 0:
        return "same as %s" % than
    return "%d%% %s than %s" % (percent, "less" if spending < previous else "more", than)


def _spending_lines(report: Dict[str, Any], today: date) -> List[str]:
    spending = report["spending"]
    line = "Spent <b>%s</b>" % esc(money(spending, "UZS"))
    change = _change(spending, report["previous_spending"], report["days"] == 7)
    if change:
        line += " · " + change
    lines = [line]
    if report["top_categories"]:
        lines.append(" · ".join("%s %s" % (esc(cat), number(total)) for cat, total in report["top_categories"]))
    largest = report["largest"]
    if largest:
        lines.append("Largest: %s %s on %s" % (
            esc(largest["name"]), number(largest["amount"]), day(largest["date"], today)))
    return lines


def _money_in_line(report: Dict[str, Any]) -> Optional[str]:
    """Income, and dollar spending when the sum spending line is already shown."""
    parts = []
    if report["income"]:
        parts.append("Income %s" % money(report["income"], "UZS"))
    if report["usd_spending"] and report["spending"] > 0:
        parts.append("%s %s" % ("also spent" if parts else "Also spent", money(report["usd_spending"], "USD")))
    return " · ".join(parts) or None


def format_week(report: Dict[str, Any], today: Optional[date] = None) -> str:
    """Text of /week and the Sunday summary (report from backend.services.weekly)."""
    today = today or date.fromisoformat(report["end"])
    span = _span(report["start"], report["end"], today)
    title = "This week so far, " + span if report["days"] < 7 else span
    lines = ["<b>%s</b>" % title, ""]
    if report["spending"] > 0:
        lines.extend(_spending_lines(report, today))
    elif report["usd_spending"]:
        lines.append("Spent <b>%s</b>" % money(report["usd_spending"], "USD"))
    else:
        lines.append("No spending this week")
    money_in = _money_in_line(report)
    if money_in:
        lines.append(money_in)
    count = report["uncategorized"]
    if count:
        lines.append("%d %s: /uncategorized" % (
            count, "payment needs a category" if count == 1 else "payments need a category"))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# /balance and /debts (plain text)
# ---------------------------------------------------------------------------

def _account_name(row: Dict[str, Any]) -> str:
    """The label first; a card keeps its masked number so two cards can be told apart."""
    account, label = row["account"], row["label"]
    if label == account:
        return account
    return "%s %s" % (label, account) if is_card(account) else label


def format_balances(rows: List[Dict[str, Any]], today: Optional[date] = None) -> str:
    lines = []
    for row in rows:
        parts = [_account_name(row)]
        if row["amount"] is None:
            parts.append("no data yet")
        else:
            parts.append(money(row["amount"], row["currency"]))
            if row["as_of"]:
                parts.append("as of %s" % day(row["as_of"], today))
        lines.append(" · ".join(parts))
    return "\n".join(lines)


def _people(balances: List[Dict[str, Any]]) -> str:
    return " · ".join("%s %s" % (b["person"], money(abs(b["amount"]), b["currency"])) for b in balances)


def format_debts(balances: List[Dict[str, Any]]) -> str:
    """Per-person balances from backend.services.debts.person_balances."""
    owed = [b for b in balances if b["amount"] > 0]
    owing = [b for b in balances if b["amount"] < 0]
    lines = []
    if owed:
        lines.append("They owe you: " + _people(owed))
    if owing:
        lines.append("You owe: " + _people(owing))
    return "\n".join(lines) or "Nobody owes anything"
