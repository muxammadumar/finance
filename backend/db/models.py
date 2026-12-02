from __future__ import annotations

import dataclasses
from typing import Optional


# ---------------------------------------------------------------------------
# Tiyin helpers  (1 UZS = 100 tiyin)
# ---------------------------------------------------------------------------

def to_tiyin(amount: float) -> int:
    """Convert a float amount to integer tiyin (cents).

    Example: 150.50 -> 15050
    """
    return int(round(amount * 100))


def from_tiyin(amount: int) -> float:
    """Convert integer tiyin back to a float amount.

    Example: 15050 -> 150.50
    """
    return amount / 100.0


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class RawMessage:
    """Represents a row in the raw_messages table."""

    id: Optional[int] = None
    message_text: str = ""
    telegram_message_id: Optional[int] = None
    chat_id: Optional[int] = None
    received_at: Optional[str] = None

    @classmethod
    def from_row(cls, row: dict) -> RawMessage:
        """Build a RawMessage from a database row dict."""
        return cls(
            id=row["id"],
            message_text=row["message_text"],
            telegram_message_id=row["telegram_message_id"],
            chat_id=row["chat_id"],
            received_at=row["received_at"],
        )

    def to_dict(self) -> dict:
        """Return a plain dict representation."""
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Transaction:
    """Represents a row in the transactions table.

    The ``amount`` and ``balance`` fields store values in **tiyin**
    (integer cents).  Use ``from_tiyin()`` to convert them to floats
    for display.
    """

    id: Optional[int] = None
    type: str = ""
    description: str = ""
    amount: int = 0              # stored in tiyin
    currency: str = ""
    card: Optional[str] = None
    merchant: Optional[str] = None
    timestamp: str = ""
    balance: Optional[int] = None  # stored in tiyin
    raw_message: str = ""
    raw_message_id: Optional[int] = None
    created_at: Optional[str] = None
    category: Optional[str] = None
    notes: Optional[str] = None

    @classmethod
    def from_row(cls, row: dict) -> Transaction:
        """Build a Transaction from a database row dict."""
        return cls(
            id=row["id"],
            type=row["type"],
            description=row["description"],
            amount=row["amount"],
            currency=row["currency"],
            card=row["card"],
            merchant=row["merchant"],
            timestamp=row["timestamp"],
            balance=row["balance"],
            raw_message=row["raw_message"],
            raw_message_id=row["raw_message_id"],
            created_at=row["created_at"],
            category=row["category"],
            notes=row["notes"],
        )

    def to_dict(self) -> dict:
        """Return a plain dict representation."""
        return dataclasses.asdict(self)

    @property
    def amount_display(self) -> float:
        """Return amount as a human-readable float (e.g. 150.50)."""
        return from_tiyin(self.amount)

    @property
    def balance_display(self) -> Optional[float]:
        """Return balance as a human-readable float, or None."""
        if self.balance is None:
            return None
        return from_tiyin(self.balance)
