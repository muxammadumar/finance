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


def format_debts(debts: Dict[str, Dict[str, float]]) -> str:
    open_debts = {c: d for c, d in debts.items() if d["owed_to_you"] or d["you_owe"]}
    if not open_debts:
        return "\U0001f91d Debts\nNo open debts recorded."

    lines = ["\U0001f91d Debts"]
    for currency, d in sorted(open_debts.items()):
        if d["owed_to_you"]:
            lines.append("Owed to you: %s" % _money(d["owed_to_you"], currency))
        if d["you_owe"]:
            lines.append("You owe: %s" % _money(d["you_owe"], currency))
    lines.append("")
    lines.append("From the categories Lent money / Debt returned and Borrowed money / Debt repayment.")
    return "\n".join(lines)
