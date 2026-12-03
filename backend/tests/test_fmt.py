"""Tests for the bot's formatters: amounts, dates, escaping and buttons."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from backend.bot import fmt
from backend.tests.html_check import assert_safe_html

NOW = datetime(2026, 12, 3, 19, 40, tzinfo=fmt.TASHKENT)
TODAY = date(2026, 12, 3)
MINUS = "−"


# ---------------------------------------------------------------------------
# money / signed
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("amount, currency, expected", [
    (45000, "UZS", "45,000 UZS"),
    (45000.0, "UZS", "45,000 UZS"),
    (1250000.5, "UZS", "1,250,000.50 UZS"),
    (0.07, "UZS", "0.07 UZS"),
    (0, "UZS", "0 UZS"),
    (20, "USD", "$20"),
    (20.5, "USD", "$20.50"),
    (1234.56, "USD", "$1,234.56"),
    (-150000, "UZS", MINUS + "150,000 UZS"),
    (-20, "USD", MINUS + "$20"),
])
def test_money(amount, currency, expected):
    assert fmt.money(amount, currency) == expected


def test_money_rounds_float_noise_to_whole():
    assert fmt.money(0.1 + 0.2 + 99.7, "UZS") == "100 UZS"


def test_number_has_no_currency():
    assert fmt.number(1500000) == "1,500,000"
    assert fmt.number(12345.678) == "12,345.68"


def test_signed_debit_uses_the_real_minus():
    assert fmt.signed({"type": "debit", "amount": 45000.0, "currency": "UZS"}) == MINUS + "45,000 UZS"


def test_signed_credit_and_dollars():
    assert fmt.signed({"type": "credit", "amount": 20.5, "currency": "USD"}) == "+$20.50"


# ---------------------------------------------------------------------------
# when / day
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("timestamp, expected", [
    ("2026-12-03 13:20", "Today 13:20"),
    ("2026-12-02 13:20", "Yesterday 13:20"),
    ("2026-12-01 09:05", "1 Dec 09:05"),
    ("2025-12-31 23:59", "31 Dec 2025 23:59"),
    ("2026-12-03 13:20:45", "Today 13:20"),
])
def test_when(timestamp, expected):
    assert fmt.when(timestamp, NOW) == expected


def test_when_converts_an_aware_now_to_tashkent():
    # 20:30 UTC on 2 Dec is already 3 Dec in Tashkent.
    utc_now = datetime(2026, 12, 2, 20, 30, tzinfo=timezone.utc)

    assert fmt.when("2026-12-03 01:00", utc_now) == "Today 01:00"


def test_when_leaves_an_unreadable_value_alone():
    assert fmt.when("soon", NOW) == "soon"


def test_when_defaults_to_the_current_time():
    assert fmt.when(datetime.now(fmt.TASHKENT).strftime("%Y-%m-%d %H:%M")).startswith("Today ")


@pytest.mark.parametrize("value, expected", [
    ("2026-12-02", "2 Dec"),
    (date(2026, 1, 15), "15 Jan"),
    ("2027-01-03", "3 Jan 2027"),
    ("2026-12-02 20:15", "2 Dec"),
])
def test_day(value, expected):
    assert fmt.day(value, TODAY) == expected


def test_day_accepts_a_datetime_as_today():
    assert fmt.day("2025-05-01", NOW) == "1 May 2025"


# ---------------------------------------------------------------------------
# esc / fold / button
# ---------------------------------------------------------------------------

def test_esc_escapes_markup():
    assert fmt.esc("A&B <x>") == "A&amp;B &lt;x&gt;"
    assert fmt.esc(None) == ""
    assert_safe_html("<b>%s</b>" % fmt.esc("A&B <x>"))


def test_fold_is_an_expandable_quote():
    text = fmt.fold(["Taxi 1", fmt.esc("A&B <x> 2")])

    assert text == "<blockquote expandable>Taxi 1\nA&amp;B &lt;x&gt; 2</blockquote>"
    assert_safe_html(text)


def test_button_with_style_serialises_it():
    button = fmt.button("Save", "ai:save:k", style="success")

    assert button.to_dict() == {"text": "Save", "callback_data": "ai:save:k", "style": "success"}


def test_button_without_style_has_none():
    assert "style" not in fmt.button("Taxi", "cat:1:Taxi").to_dict()


def test_html_check_rejects_broken_markup():
    for bad in ("<b>open", "A&B", "<u>x</u>", "1 < 2", "<blockquote foo>x</blockquote>"):
        with pytest.raises(AssertionError):
            assert_safe_html(bad)
