"""Tests for the Stats screen: monthly flows, categories, merchants, pace, net worth, USD rate."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import date

import pytest

from backend.services import fx, stats
from backend.tests.test_webapp import _insert, client, db_path  # noqa: F401 (fixtures)

UZS = 100  # tiyin per sum


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Monthly flows and savings rate
# ---------------------------------------------------------------------------

def test_flows_start_at_the_first_month_with_data(db_path):  # noqa: F811
    _insert(db_path, "credit", 10_000_000 * UZS, timestamp="2026-11-05 10:00", category="Salary")
    _insert(db_path, "debit", 4_000_000 * UZS, timestamp="2026-11-20 10:00", category="Groceries")
    _insert(db_path, "debit", 1_000_000 * UZS, timestamp="2026-12-02 10:00", category="Taxi")

    flows = run(stats.monthly_flows(2026, 12))

    assert [m["month"] for m in flows] == ["2026-11", "2026-12"]
    assert flows[0] == {"month": "2026-11", "income": 10_000_000.0, "spending": 4_000_000.0,
                        "net": 6_000_000.0, "savings_rate": 0.6}
    assert flows[1]["savings_rate"] is None  # no income yet: no rate, not -100%


def test_flows_cover_at_most_six_months(db_path):  # noqa: F811
    for month in range(1, 13):
        _insert(db_path, "debit", 1_000 * UZS, timestamp="2026-%02d-10 10:00" % month)

    flows = run(stats.monthly_flows(2026, 12))

    assert [m["month"] for m in flows] == ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]


def test_flows_leave_out_transfers_and_the_split_off_part(db_path):  # noqa: F811
    tx = _insert(db_path, "debit", 300_000 * UZS, timestamp="2026-12-02 10:00", category="Food & Cafes")
    _insert(db_path, "debit", 500_000 * UZS, timestamp="2026-12-02 11:00")
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE transactions SET shared_amount = ? WHERE id = ?", (200_000 * UZS, tx))
    conn.execute("UPDATE transactions SET kind = 'transfer' WHERE id != ?", (tx,))
    conn.commit()
    conn.close()

    assert run(stats.monthly_flows(2026, 12))[0]["spending"] == 100_000.0


# ---------------------------------------------------------------------------
# Categories against last month
# ---------------------------------------------------------------------------

def test_categories_compare_with_last_month(db_path):  # noqa: F811
    _insert(db_path, "debit", 200_000 * UZS, timestamp="2026-11-10 10:00", category="Taxi")
    _insert(db_path, "debit", 300_000 * UZS, timestamp="2026-12-02 10:00", category="Taxi")
    _insert(db_path, "debit", 50_000 * UZS, timestamp="2026-12-02 10:00", category="Health")

    result = run(stats.category_changes(2026, 12))

    assert result["has_last"] is True
    assert result["compared_days"] is None
    assert result["rows"] == [
        {"category": "Taxi", "this": 300_000.0, "last": 200_000.0},
        {"category": "Health", "this": 50_000.0, "last": 0.0},
    ]


def test_categories_have_no_last_month_before_the_data_starts(db_path):  # noqa: F811
    _insert(db_path, "debit", 300_000 * UZS, timestamp="2026-12-02 10:00", category="Taxi")

    result = run(stats.category_changes(2026, 12))

    assert result["has_last"] is False
    assert result["rows"] == [{"category": "Taxi", "this": 300_000.0, "last": None}]


def test_current_month_is_compared_with_the_same_days_of_last_month(db_path):  # noqa: F811
    _insert(db_path, "debit", 100_000 * UZS, timestamp="2026-11-02 10:00", category="Taxi")
    _insert(db_path, "debit", 900_000 * UZS, timestamp="2026-11-20 10:00", category="Taxi")
    _insert(db_path, "debit", 150_000 * UZS, timestamp="2026-12-03 10:00", category="Taxi")

    result = run(stats.category_changes(2026, 12, until_day=3))

    assert result["compared_days"] == 3
    assert result["rows"] == [{"category": "Taxi", "this": 150_000.0, "last": 100_000.0}]


def test_categories_include_one_that_stopped(db_path):  # noqa: F811
    _insert(db_path, "debit", 90_000 * UZS, timestamp="2026-11-10 10:00", category="Rent")
    _insert(db_path, "debit", 10_000 * UZS, timestamp="2026-12-02 10:00", category="Taxi")

    rows = run(stats.category_changes(2026, 12))["rows"]

    assert rows[-1] == {"category": "Rent", "this": 0.0, "last": 90_000.0}


def test_daily_series_for_this_and_last_month(db_path):  # noqa: F811
    _insert(db_path, "debit", 100_000 * UZS, timestamp="2026-11-02 10:00", category="Taxi")
    _insert(db_path, "debit", 40_000 * UZS, timestamp="2026-12-03 10:00", category="Taxi")

    daily = run(stats.daily_series(2026, 12))

    assert len(daily["this"]) == 31 and daily["this"][2] == 40_000.0
    assert len(daily["last"]) == 30 and daily["last"][1] == 100_000.0


def test_daily_series_has_no_last_month_before_the_data(db_path):  # noqa: F811
    _insert(db_path, "debit", 40_000 * UZS, timestamp="2026-12-03 10:00")

    assert run(stats.daily_series(2026, 12))["last"] is None


# ---------------------------------------------------------------------------
# Top merchants
# ---------------------------------------------------------------------------

def test_top_merchants_by_spending_this_month(db_path):  # noqa: F811
    for merchant, amount in (("A", 10), ("B", 50), ("B", 30), ("C", 20), ("D", 5), ("E", 1), ("F", 2)):
        _insert(db_path, "debit", amount * 1_000 * UZS, merchant=merchant, timestamp="2026-12-02 10:00")
    _insert(db_path, "debit", 999_000 * UZS, merchant="OLD", timestamp="2026-11-02 10:00")
    _insert(db_path, "credit", 999_000 * UZS, merchant="EMPLOYER", timestamp="2026-12-02 10:00")

    top = run(stats.top_merchants(2026, 12))

    assert top == [
        {"merchant": "B", "total": 80_000.0, "count": 2},
        {"merchant": "C", "total": 20_000.0, "count": 1},
        {"merchant": "A", "total": 10_000.0, "count": 1},
        {"merchant": "D", "total": 5_000.0, "count": 1},
        {"merchant": "F", "total": 2_000.0, "count": 1},
    ]


# ---------------------------------------------------------------------------
# Pace
# ---------------------------------------------------------------------------

def test_pace_projects_the_current_month_after_a_week():
    pace = stats.pace(700_000.0, 2026, 12, today=date(2026, 12, 7))

    assert pace == {"days": 7, "average_daily": 100_000.0, "projected": 3_100_000.0}


def test_pace_does_not_project_from_a_few_days():
    pace = stats.pace(300_000.0, 2026, 12, today=date(2026, 12, 3))

    assert pace == {"days": 3, "average_daily": 100_000.0, "projected": None}


def test_pace_of_a_finished_month_uses_all_its_days():
    pace = stats.pace(3_000_000.0, 2026, 11, today=date(2026, 12, 3))

    assert pace == {"days": 30, "average_daily": 100_000.0, "projected": None}


# ---------------------------------------------------------------------------
# Safe to spend today
# ---------------------------------------------------------------------------

def test_safe_to_spend_divides_what_is_left_by_the_days_left_counting_today():
    safe = stats.safe_to_spend(12_000_000.0, 3_000_000.0, 2026, 12, today=date(2026, 12, 3))

    # 31 - 3 + 1 = 29 days, today included
    assert safe == {"status": "ok", "left": 9_000_000.0, "days_left": 29, "per_day": 310_344.82}


def test_safe_to_spend_rounds_down_to_the_tiyin():
    safe = stats.safe_to_spend(100.0, 0.0, 2026, 12, today=date(2026, 12, 29))

    assert safe["per_day"] == 33.33  # 10000 tiyin / 3 days, never rounded up


def test_safe_to_spend_on_the_last_day_is_all_that_is_left():
    safe = stats.safe_to_spend(1_000_000.0, 400_000.0, 2026, 11, today=date(2026, 11, 30))

    assert (safe["days_left"], safe["per_day"]) == (1, 600_000.0)


def test_safe_to_spend_without_income_gives_no_figure():
    safe = stats.safe_to_spend(0.0, 250_000.0, 2026, 12, today=date(2026, 12, 3))

    assert safe == {"status": "no_income", "left": -250_000.0, "days_left": 29, "per_day": None}


@pytest.mark.parametrize("spending", [5_000_000.0, 5_000_000.01, 7_000_000.0])
def test_safe_to_spend_when_nothing_is_left(spending):
    safe = stats.safe_to_spend(5_000_000.0, spending, 2026, 12, today=date(2026, 12, 3))

    assert safe["status"] == "spent"
    assert safe["per_day"] is None
    assert safe["left"] <= 0


@pytest.mark.parametrize("year, month", [(2026, 11), (2027, 1)])
def test_safe_to_spend_is_only_for_the_current_month(year, month):
    assert stats.safe_to_spend(12_000_000.0, 1_000.0, year, month, today=date(2026, 12, 3)) is None


# ---------------------------------------------------------------------------
# Net worth
# ---------------------------------------------------------------------------

BALANCES = [
    {"account": "***1111", "currency": "UZS", "amount": 2_000_000.0},
    {"account": "***2222", "currency": "UZS", "amount": None},
    {"account": "Cash UZS", "currency": "UZS", "amount": 150_000.0},
    {"account": "Cash USD", "currency": "USD", "amount": 800.0},
]


def test_net_worth_converts_dollars_at_the_rate():
    worth = stats.net_worth(BALANCES, {"rate": 12_500.0, "date": "2026-12-03"})

    assert worth == {
        "cards": 2_000_000.0, "cash_uzs": 150_000.0, "usd": 800.0,
        "rate": 12_500.0, "rate_date": "2026-12-03", "total": 12_150_000.0,
    }


def test_net_worth_without_a_rate_has_no_single_total():
    worth = stats.net_worth(BALANCES, None)

    assert worth["total"] is None
    assert worth["usd"] == 800.0


def test_net_worth_with_no_dollars_needs_no_rate():
    worth = stats.net_worth(BALANCES[:3], None)

    assert worth["total"] == 2_150_000.0


# ---------------------------------------------------------------------------
# USD rate (Central Bank of Uzbekistan)
# ---------------------------------------------------------------------------

CBU_SAMPLE = [{"Ccy": "USD", "Rate": "12650.45", "Date": "03.12.2026", "Nominal": "1"}]


def test_parse_cbu_rate():
    assert fx.parse_cbu(CBU_SAMPLE) == {"rate": 12650.45, "date": "2026-12-03"}


@pytest.mark.parametrize("payload", [[], {}, [{"Ccy": "USD"}], [{"Rate": "x", "Date": "03.12.2026"}], None])
def test_parse_cbu_rejects_unexpected_shapes(payload):
    assert fx.parse_cbu(payload) is None


def test_rate_is_cached_and_kept_when_the_bank_fails(monkeypatch):
    calls = []

    async def fetch_ok():
        calls.append(1)
        return CBU_SAMPLE

    async def fetch_fail():
        raise OSError("down")

    monkeypatch.setattr(fx, "_cache", None)
    monkeypatch.setattr(fx, "_fetch", fetch_ok)
    assert run(fx.usd_rate(now=1000.0))["rate"] == 12650.45
    assert run(fx.usd_rate(now=1001.0))["rate"] == 12650.45
    assert len(calls) == 1  # the second call is served from the cache

    monkeypatch.setattr(fx, "_fetch", fetch_fail)
    stale = run(fx.usd_rate(now=1000.0 + fx.CACHE_SECONDS + 1))
    assert stale["rate"] == 12650.45  # the last good rate beats none


def test_rate_is_none_when_never_fetched(monkeypatch):
    async def fetch_fail():
        raise OSError("down")

    monkeypatch.setattr(fx, "_cache", None)
    monkeypatch.setattr(fx, "_fetch", fetch_fail)

    assert run(fx.usd_rate(now=1.0)) is None


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

def test_stats_endpoint(client, db_path, monkeypatch):  # noqa: F811
    async def rate():
        return {"rate": 12_500.0, "date": "2026-12-03"}

    monkeypatch.setattr(fx, "usd_rate", rate)
    _insert(db_path, "debit", 100_000 * UZS, timestamp="2026-12-02 10:00", category="Taxi", balance=2_000_000 * UZS)

    body = client.get("/api/app/stats?month=2026-12").json()

    assert body["month"] == "2026-12"
    assert body["flows"][-1]["spending"] == 100_000.0
    assert body["categories"]["rows"][0]["category"] == "Taxi"
    assert body["merchants"][0]["merchant"] == "CAFE"
    assert body["daily"]["this"][1] == 100_000.0
    assert body["pace"]["average_daily"] > 0
    assert body["net_worth"]["total"] == 2_000_000.0


def test_stats_endpoint_needs_auth(client):  # noqa: F811
    assert client.get("/api/app/stats", headers={"Authorization": ""}).status_code == 401


# ---------------------------------------------------------------------------
# Dollar spending, kept apart from the sum figures
# ---------------------------------------------------------------------------

def test_usd_spending_per_category(db_path):  # noqa: F811
    _insert(db_path, "debit", 20 * UZS, timestamp="2026-12-02 10:00", category="Food & Cafes", currency="USD", card="Cash USD")
    _insert(db_path, "debit", 1250, timestamp="2026-12-03 10:00", category="Taxi", currency="USD", card="Cash USD")
    _insert(db_path, "debit", 5 * UZS, timestamp="2026-12-03 11:00", category="Taxi", currency="USD", card="Cash USD")
    _insert(db_path, "debit", 900_000 * UZS, timestamp="2026-12-02 10:00", category="Food & Cafes")

    result = run(stats.usd_spending(2026, 12))

    assert result == {"total": 37.5, "rows": [
        {"category": "Food & Cafes", "total": 20.0},
        {"category": "Taxi", "total": 17.5},
    ]}


def test_usd_spending_counts_like_the_sum_figures(db_path):  # noqa: F811
    tx = _insert(db_path, "debit", 30 * UZS, timestamp="2026-12-02 10:00", category="Food & Cafes", currency="USD")
    exchange = _insert(db_path, "debit", 100 * UZS, timestamp="2026-12-02 10:00", currency="USD")
    _insert(db_path, "debit", 50 * UZS, timestamp="2026-12-02 10:00", category="Lent money", currency="USD")
    _insert(db_path, "debit", 40 * UZS, timestamp="2026-11-02 10:00", category="Taxi", currency="USD")
    _insert(db_path, "credit", 500 * UZS, timestamp="2026-12-02 10:00", category="Salary", currency="USD")
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE transactions SET shared_amount = ? WHERE id = ?", (20 * UZS, tx))
    conn.execute("UPDATE transactions SET kind = 'exchange' WHERE id = ?", (exchange,))
    conn.commit()
    conn.close()

    assert run(stats.usd_spending(2026, 12)) == {"total": 10.0, "rows": [{"category": "Food & Cafes", "total": 10.0}]}


def test_usd_spending_is_empty_without_dollars(db_path):  # noqa: F811
    _insert(db_path, "debit", 900_000 * UZS, timestamp="2026-12-02 10:00", category="Food & Cafes")

    assert run(stats.usd_spending(2026, 12)) == {"total": 0.0, "rows": []}


def test_stats_endpoint_keeps_dollars_apart(client, db_path):  # noqa: F811
    _insert(db_path, "debit", 20 * UZS, timestamp="2026-12-02 10:00", category="Taxi", currency="USD")
    _insert(db_path, "debit", 100_000 * UZS, timestamp="2026-12-02 10:00", category="Taxi")

    body = client.get("/api/app/stats?month=2026-12").json()

    assert body["usd"] == {"total": 20.0, "rows": [{"category": "Taxi", "total": 20.0}]}
    assert body["flows"][-1]["spending"] == 100_000.0
    assert body["categories"]["rows"] == [{"category": "Taxi", "this": 100_000.0, "last": None}]
