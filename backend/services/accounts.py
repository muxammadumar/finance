"""The user's money accounts: bank cards and cash.

Configured on the server (not in the public repo) via ACCOUNTS, as
comma-separated ``name:label`` pairs, e.g.::

    ACCOUNTS=***1234:Uzcard,***5678:Uzum Visa,Cash UZS:Cash in sum,Cash USD:Cash in dollars

Card accounts are named like the ``card`` column of bank transactions
(``***1234``); everything else is a cash account.
"""

from __future__ import annotations

import os
from typing import Dict

DEFAULT_ACCOUNTS = "Cash UZS:Cash in sum,Cash USD:Cash in dollars"
_CARD_PREFIX = "***"


def parse_accounts(value: str) -> Dict[str, str]:
    """Parse ``name:label`` pairs into an ordered {name: label} dict."""
    accounts = {}  # type: Dict[str, str]
    for item in (value or "").split(","):
        name, _, label = item.partition(":")
        name = name.strip()
        if name:
            accounts[name] = label.strip() or name
    return accounts or parse_accounts(DEFAULT_ACCOUNTS)


def get_accounts() -> Dict[str, str]:
    return parse_accounts(os.getenv("ACCOUNTS", ""))


def is_card(account: str) -> bool:
    """Card transactions come from bank alerts; cash ones only from the user."""
    return account.startswith(_CARD_PREFIX)
