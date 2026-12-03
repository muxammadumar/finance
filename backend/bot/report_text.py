"""Telegram message text for the /month, /week, /balance and /debts reports."""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any, Dict, List, Optional


def _money(amount: float, currency: str) -> str:
    return "{:,.2f} {}".format(amount, currency)


def format_month(year: int, month: int, report: Dict[str, Dict[str, Any]]) -> str:
    title = "\U0001f4ca %s %d" % (calendar.month_name[month], year)
    if not report:
        return title + "\nNo transactions."

    lines = [title]
    for currency, section in sorted(report.items()):
        lines.append("")
        lines.append("[%s]" % currency)
        lines.append("➕ Income: %s" % _money(section["income_total"], currency))
        lines.extend("    %s: %s" % (cat, _money(total, currency)) for cat, total in section["income"])
        lines.append("➖ Spending: %s" % _money(section["expense_total"], currency))
        lines.extend("    %s: %s" % (cat, _money(total, currency)) for cat, total in section["expense"])
        net = section["income_total"] - section["expense_total"]
        lines.append("= Net: %s" % _money(net, currency))
    lines.append("")
    lines.append("Transfers between your accounts and exchanges are not counted.")
    return "\n".join(lines)


def _day(value: str, with_year: bool) -> str:
    day = date.fromisoformat(value)
    text = "%d %s" % (day.day, calendar.month_abbr[day.month])
    return "%s %d" % (text, day.year) if with_year else text


def _week_title(report: Dict[str, Any]) -> str:
    start, end = report["start"], report["end"]
    same_year = start[:4] == end[:4]
    span = "%s – %s" % (_day(start, not same_year), _day(end, True))
    if report["days"] < 7:
        return "\U0001f4c5 This week so far, " + span
    return "\U0001f4c5 Week of " + span


def _change(spending: float, previous: Optional[float], whole_week: bool) -> Optional[str]:
    """"12% less than the week before"; None when there is nothing to compare with."""
    if not previous:
        return None
    than = "the week before" if whole_week else "the same days last week"
    percent = int(round(abs(spending - previous) / previous * 100))
    if percent == 0:
        return "Same as %s." % than
    return "%d%% %s than %s." % (percent, "less" if spending < previous else "more", than)


def format_week(report: Dict[str, Any]) -> str:
    """Text of /week and the Sunday summary (report from backend.services.weekly)."""
    lines = [_week_title(report), ""]
    spending = report["spending"]
    if spending > 0:
        lines.append("➖ Spending: %s" % _money(spending, "UZS"))
        change = _change(spending, report["previous_spending"], report["days"] == 7)
        if change:
            lines.append(change)
        lines.extend("    %s: %s" % (cat, _money(total, "UZS")) for cat, total in report["top_categories"])
        largest = report["largest"]
        if largest:
            lines.append("Largest payment: %s, %s on %s" % (
                largest["name"], _money(largest["amount"], "UZS"), _day(largest["date"], False)))
    elif not report["usd_spending"]:
        lines.append("No spending this week.")
    if report["usd_spending"]:
        lines.append("Also spent %s." % _money(report["usd_spending"], "USD"))
    if report["income"]:
        lines.append("➕ Income: %s" % _money(report["income"], "UZS"))
    count = report["uncategorized"]
    if count:
        lines.append("")
        lines.append("%d %s: /uncategorized" % (
            count, "transaction still needs a category" if count == 1 else "transactions still need a category"))
    return "\n".join(lines)


def format_balances(rows: List[Dict[str, Any]]) -> str:
    lines = ["\U0001f4b3 Balances"]
    for row in rows:
        name = row["account"] if row["label"] == row["account"] else "%s (%s)" % (row["account"], row["label"])
        if row["amount"] is None:
            lines.append("%s: no data" % name)
            continue
        line = "%s: %s" % (name, _money(row["amount"], row["currency"]))
        if row["as_of"]:
            line += "  (bank, %s)" % row["as_of"]
        lines.append(line)
    lines.append("")
    lines.append("Cash balances count only what you've recorded in the bot.")
    return "\n".join(lines)


def format_debts(balances: List[Dict[str, Any]]) -> str:
    """Per-person balances from backend.services.debts.person_balances."""
    if not balances:
        return "\U0001f91d Debts\nNobody owes anything."

    owed = [b for b in balances if b["amount"] > 0]
    owing = [b for b in balances if b["amount"] < 0]
    lines = ["\U0001f91d Debts"]
    if owed:
        lines.append("")
        lines.append("Owe you:")
        lines.extend("    %s: %s" % (b["person"], _money(b["amount"], b["currency"])) for b in owed)
    if owing:
        lines.append("")
        lines.append("You owe:")
        lines.extend("    %s: %s" % (b["person"], _money(-b["amount"], b["currency"])) for b in owing)
    return "\n".join(lines)
