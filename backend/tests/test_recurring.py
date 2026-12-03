"""Tests for spotting regular payments (subscriptions, bills) on the Stats tab."""

from __future__ import annotations

import asyncio
import sqlite3

import pytest

from backend.services import recurring
from backend.tests.test_webapp import _insert, client, db_path  # noqa: F401 (fixtures)

UZS = 100  # tiyin per sum


def run(coro):
    return asyncio.run(coro)


def _pay(db_path, day, amount=90_000, merchant="STREAMING SERVICE", category="Subscriptions", **kwargs):  # noqa: F811
    return _insert(db_path, "debit", amount * UZS, timestamp="%s 09:00" % day,
                   merchant=merchant, category=category, **kwargs)


def _merchants(result):
    return [row["merchant"] for row in result["rows"]]


def test_two_consecutive_months_make_a_regular_payment(db_path):  # noqa: F811
    _pay(db_path, "2026-11-14")
    _pay(db_path, "2026-12-15", amount=95_000)

    result = run(recurring.regular_payments(2026, 12))

    assert result == {
        "rows": [{
            "merchant": "STREAMING SERVICE", "category": "Subscriptions", "amount": 95_000.0,
            "day": 15, "next_date": "2027-01-15", "paid_this_month": True, "months": 2,
        }],
        "monthly_total": 95_000.0,
    }


def test_one_month_is_not_enough(db_path):  # noqa: F811
    _pay(db_path, "2026-12-14")

    assert run(recurring.regular_payments(2026, 12)) == {"rows": [], "monthly_total": 0.0}


def test_not_yet_paid_this_month_counts_from_last_month(db_path):  # noqa: F811
    _pay(db_path, "2026-10-14")
    _pay(db_path, "2026-11-14")

    (row,) = run(recurring.regular_payments(2026, 12))["rows"]

    assert (row["paid_this_month"], row["next_date"], row["months"]) == (False, "2026-12-14", 2)


def test_two_payments_in_one_month_are_not_regular(db_path):  # noqa: F811
    _pay(db_path, "2026-11-14")
    _pay(db_path, "2026-12-14")
    _pay(db_path, "2026-12-20")

    assert run(recurring.regular_payments(2026, 12))["rows"] == []


def test_amounts_thirty_percent_apart_are_not_regular(db_path):  # noqa: F811
    _pay(db_path, "2026-11-14", amount=100_000)
    _pay(db_path, "2026-12-14", amount=130_000)

    assert run(recurring.regular_payments(2026, 12))["rows"] == []


def test_days_far_apart_are_not_regular(db_path):  # noqa: F811
    _pay(db_path, "2026-11-02")
    _pay(db_path, "2026-12-20")

    assert run(recurring.regular_payments(2026, 12))["rows"] == []


def test_a_gap_month_breaks_the_run(db_path):  # noqa: F811
    _pay(db_path, "2026-09-14")
    _pay(db_path, "2026-10-14")
    _pay(db_path, "2026-12-14")

    assert run(recurring.regular_payments(2026, 12))["rows"] == []


def test_counts_consecutive_months_within_the_window(db_path):  # noqa: F811
    for month in ("2026-08", "2026-09", "2026-10", "2026-11", "2026-12"):
        _pay(db_path, month + "-14")

    (row,) = run(recurring.regular_payments(2026, 12))["rows"]

    assert row["months"] == 4  # the window is four months


def test_an_odd_older_month_does_not_hide_a_steady_recent_run(db_path):  # noqa: F811
    _pay(db_path, "2026-10-14", amount=300_000)
    _pay(db_path, "2026-11-14")
    _pay(db_path, "2026-12-14")

    (row,) = run(recurring.regular_payments(2026, 12))["rows"]

    assert row["months"] == 2


def test_split_share_is_the_amount(db_path):  # noqa: F811
    _pay(db_path, "2026-11-14", amount=300_000, merchant="INTERNET PROVIDER", category="Mobile & Internet")
    tx = _pay(db_path, "2026-12-14", amount=300_000, merchant="INTERNET PROVIDER", category="Mobile & Internet")
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE transactions SET shared_amount = ? WHERE id = ?", (200_000 * UZS, tx))
    conn.commit()
    conn.close()

    # 300k then the user's own 100k: too far apart to be one regular payment.
    assert run(recurring.regular_payments(2026, 12))["rows"] == []


def test_split_shares_that_agree_are_regular(db_path):  # noqa: F811
    ids = [_pay(db_path, day, amount=300_000) for day in ("2026-11-14", "2026-12-14")]
    conn = sqlite3.connect(db_path)
    for tx in ids:
        conn.execute("UPDATE transactions SET shared_amount = ? WHERE id = ?", (200_000 * UZS, tx))
    conn.commit()
    conn.close()

    (row,) = run(recurring.regular_payments(2026, 12))["rows"]

    assert row["amount"] == 100_000.0


@pytest.mark.parametrize("category", ["Lent money", "Debt repayment"])
def test_debt_categories_are_not_regular_payments(db_path, category):  # noqa: F811
    _pay(db_path, "2026-11-14", category=category)
    _pay(db_path, "2026-12-14", category=category)

    assert run(recurring.regular_payments(2026, 12))["rows"] == []


def test_transfers_dollars_and_income_are_not_regular_payments(db_path):  # noqa: F811
    a = _pay(db_path, "2026-11-14", merchant="OWN CARD")
    b = _pay(db_path, "2026-12-14", merchant="OWN CARD")
    _pay(db_path, "2026-11-14", merchant="USD SHOP", currency="USD")
    _pay(db_path, "2026-12-14", merchant="USD SHOP", currency="USD")
    _insert(db_path, "credit", 100 * UZS, timestamp="2026-11-05 09:00", merchant="EMPLOYER")
    _insert(db_path, "credit", 100 * UZS, timestamp="2026-12-05 09:00", merchant="EMPLOYER")
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE transactions SET kind = 'transfer' WHERE id IN (?, ?)", (a, b))
    conn.commit()
    conn.close()

    assert run(recurring.regular_payments(2026, 12))["rows"] == []


def test_payments_without_a_merchant_are_left_out(db_path):  # noqa: F811
    _pay(db_path, "2026-11-14", merchant="")
    _pay(db_path, "2026-12-14", merchant="")

    assert run(recurring.regular_payments(2026, 12))["rows"] == []


def test_next_date_clamps_to_a_short_month(db_path):  # noqa: F811
    _pay(db_path, "2026-12-31")
    _pay(db_path, "2027-01-31")

    (row,) = run(recurring.regular_payments(2027, 1))["rows"]

    assert row["next_date"] == "2027-02-28"


def test_next_date_clamps_in_a_leap_year(db_path):  # noqa: F811
    _pay(db_path, "2027-12-31")
    _pay(db_path, "2028-01-31")

    (row,) = run(recurring.regular_payments(2028, 1))["rows"]

    assert row["next_date"] == "2028-02-29"


def test_rows_are_ordered_by_next_date_with_a_total(db_path):  # noqa: F811
    _pay(db_path, "2026-11-20", amount=90_000)
    _pay(db_path, "2026-12-20", amount=90_000)
    _pay(db_path, "2026-11-03", amount=150_000, merchant="INTERNET PROVIDER", category="Mobile & Internet")
    _pay(db_path, "2026-12-03", amount=150_000, merchant="INTERNET PROVIDER", category="Mobile & Internet")

    result = run(recurring.regular_payments(2026, 12))

    assert _merchants(result) == ["INTERNET PROVIDER", "STREAMING SERVICE"]
    assert result["monthly_total"] == 240_000.0


def test_category_is_the_latest_one(db_path):  # noqa: F811
    _pay(db_path, "2026-11-14", category=None)
    _pay(db_path, "2026-12-14", category="Subscriptions")

    (row,) = run(recurring.regular_payments(2026, 12))["rows"]

    assert row["category"] == "Subscriptions"


def test_stats_endpoint_carries_regular_payments(client, db_path):  # noqa: F811
    _pay(db_path, "2026-11-14")
    _pay(db_path, "2026-12-14")

    body = client.get("/api/app/stats?month=2026-12").json()

    assert body["regular"]["rows"][0]["merchant"] == "STREAMING SERVICE"
    assert body["regular"]["monthly_total"] == 90_000.0
