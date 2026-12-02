"""REST endpoints for analytics / summaries."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter

from backend.services import transactions as svc

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary")
async def monthly_summary(
    year: Optional[int] = None,
    month: Optional[int] = None,
    currency: str = svc.DEFAULT_CURRENCY,
):
    """Return total debit, credit, net, and tx count for a month in one currency."""
    now = datetime.now()
    y = year if year is not None else now.year
    m = month if month is not None else now.month
    return await svc.get_monthly_summary(y, m, currency)


@router.get("/balance-trend")
async def balance_trend(days: int = 30):
    """Return balance data points over the last N days."""
    return await svc.get_balance_trend(days)


@router.get("/spending-by-merchant")
async def spending_by_merchant(currency: str = svc.DEFAULT_CURRENCY):
    """Return total spending in one currency grouped by merchant."""
    return await svc.get_spending_by_merchant(currency)


@router.get("/daily-spending")
async def daily_spending(currency: str = svc.DEFAULT_CURRENCY):
    """Return daily debit totals in one currency."""
    return await svc.get_daily_spending(currency)


@router.get("/categories")
async def categories():
    """Return list of distinct categories and list of distinct cards."""
    cats = await svc.get_categories()
    cards = await svc.get_cards()
    return {"categories": cats, "cards": cards}
