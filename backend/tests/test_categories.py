"""Tests for the category keyboards: expense buttons on debits, income on credits."""

from __future__ import annotations

from backend.bot.notifications import (
    EXPENSE_CATEGORIES,
    INCOME_CATEGORIES,
    _build_keyboard,
)

TELEGRAM_CALLBACK_DATA_LIMIT = 64  # bytes


def _buttons(keyboard):
    return [button for row in keyboard.inline_keyboard for button in row]


def test_debit_gets_expense_categories():
    labels = [b.text for b in _buttons(_build_keyboard(7, "debit"))]

    assert labels == EXPENSE_CATEGORIES


def test_credit_gets_income_categories():
    labels = [b.text for b in _buttons(_build_keyboard(7, "credit"))]

    assert labels == INCOME_CATEGORIES


def test_income_includes_salary_and_both_kinds_of_debt():
    assert {"Salary", "Borrowed money", "Debt returned"} <= set(INCOME_CATEGORIES)


def test_expense_includes_lending_and_repaying_debt():
    assert {"Lent money", "Debt repayment"} <= set(EXPENSE_CATEGORIES)


def test_both_lists_end_with_other_for_custom_text():
    assert EXPENSE_CATEGORIES[-1] == "Other"
    assert INCOME_CATEGORIES[-1] == "Other"


def test_callback_data_format_and_telegram_size_limit():
    big_id = 10**9
    for tx_type in ("debit", "credit"):
        for button in _buttons(_build_keyboard(big_id, tx_type)):
            assert button.callback_data == "cat:%d:%s" % (big_id, button.text)
            assert len(button.callback_data.encode()) <= TELEGRAM_CALLBACK_DATA_LIMIT


def test_two_buttons_per_row():
    rows = _build_keyboard(7, "debit").inline_keyboard

    assert all(len(row) <= 2 for row in rows)
