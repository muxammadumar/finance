"""Telegram message text for the /month, /balance and /debts reports."""

from __future__ import annotations

import calendar
from typing import Any, Dict, List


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
