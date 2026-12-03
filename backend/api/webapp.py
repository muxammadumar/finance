"""API for the Telegram Mini App (the web UI opened from the bot).

Every route requires the owner's Telegram initData (see webapp_auth). This is
the second router reachable from the internet, next to /api/ingest/sms.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.api.webapp_auth import require_owner
from backend.bot.notifications import EXPENSE_CATEGORIES, INCOME_CATEGORIES
from backend.services import budgets, debts, fx, recurring, reports, stats
from backend.services import transactions as svc
from backend.services.accounts import get_accounts, is_card
from backend.services.ai_entry import TASHKENT, TIMESTAMP_FORMAT, AIEntryError, build_entry
from backend.services.manual_entry import EntrySaveError, save_entry, set_cash_balance

router = APIRouter(prefix="/api/app", tags=["webapp"], dependencies=[Depends(require_owner)])

MAX_PAGE_SIZE = 100
MAX_TEXT = 200


def _now() -> datetime:
    return datetime.now(TASHKENT)


def _parse_month(month: Optional[str]):
    if not month:
        now = _now()
        return now.year, now.month
    try:
        parsed = datetime.strptime(month, "%Y-%m")
    except ValueError:
        raise HTTPException(status_code=400, detail="month must be YYYY-MM")
    return parsed.year, parsed.month


async def _transaction_or_404(tx_id: int) -> Dict[str, Any]:
    tx = await svc.get_transaction(tx_id)
    if tx is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return tx


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------

@router.get("/meta")
async def meta():
    return {
        "accounts": [
            {"name": name, "label": label, "is_card": is_card(name)}
            for name, label in get_accounts().items()
        ],
        "expense_categories": EXPENSE_CATEGORIES,
        "income_categories": INCOME_CATEGORIES,
    }


@router.get("/summary")
async def summary(month: Optional[str] = None):
    """Home: the month, money now, and (current month only) what is safe to spend and budgets."""
    year, month_num = _parse_month(month)
    today = _now().date()
    is_current = (today.year, today.month) == (year, month_num)
    report = await reports.month_report(year, month_num)
    uzs = report.get(stats.CURRENCY, {})
    return {
        "year": year,
        "month_number": month_num,
        "month": report,
        "daily": await reports.daily_spending(year, month_num),
        "balances": await reports.balances(get_accounts()),
        "debts": await debts.person_balances(),
        "safe_to_spend": stats.safe_to_spend(
            uzs.get("income_total", 0.0), uzs.get("expense_total", 0.0), year, month_num, today,
        ),
        "budgets": await budgets.budget_status(year, month_num, today) if is_current else [],
        "uncategorized": await _uncategorized(),
    }


async def _uncategorized() -> Dict[str, Any]:
    """How many payments wait for a category (what the bot's /uncategorized lists), any month.

    ``latest_month`` is the month of the newest one, where History opens.
    """
    rows = await svc.get_uncategorized()
    return {"count": len(rows), "latest_month": rows[0]["timestamp"][:7] if rows else None}


def _running_day(year: int, month: int) -> Optional[int]:
    """Today's day of the month if *month* is the current one, else None."""
    now = _now()
    return now.day if (now.year, now.month) == (year, month) else None


@router.get("/stats")
async def stats_view(month: Optional[str] = None):
    """The Stats tab: six months of flows, this month in detail, net worth now."""
    year, month_num = _parse_month(month)
    flows = await stats.monthly_flows(year, month_num)
    this_month = next((f for f in flows if f["month"] == "%04d-%02d" % (year, month_num)), None)
    spending = this_month["spending"] if this_month else 0.0
    return {
        "month": "%04d-%02d" % (year, month_num),
        "flows": flows,
        "categories": await stats.category_changes(year, month_num, until_day=_running_day(year, month_num)),
        "merchants": await stats.top_merchants(year, month_num),
        "daily": await stats.daily_series(year, month_num),
        "pace": stats.pace(spending, year, month_num, _now().date()),
        "net_worth": stats.net_worth(await reports.balances(get_accounts()), await fx.usd_rate()),
        "budgets": await budgets.budget_status(year, month_num, _now().date()),
        "regular": await recurring.regular_payments(year, month_num),
        "usd": await stats.usd_spending(year, month_num),
    }


@router.get("/transactions")
async def transactions(
    month: Optional[str] = None,
    card: Optional[str] = None,
    category: Optional[str] = None,
    type: Optional[Literal["debit", "credit"]] = None,
    q: Optional[str] = Query(None, max_length=MAX_TEXT),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=MAX_PAGE_SIZE),
):
    month_prefix = None
    if month:
        year, month_num = _parse_month(month)
        month_prefix = "%04d-%02d" % (year, month_num)
    rows, total = await svc.search_transactions(
        month_prefix=month_prefix, card=card, category=category, tx_type=type,
        query=q, page=page, per_page=per_page,
    )
    return {"transactions": rows, "total": total, "page": page, "per_page": per_page}


@router.get("/debts/{person}")
async def debt_history(person: str):
    return await debts.person_history(person)


# ---------------------------------------------------------------------------
# Transaction edits
# ---------------------------------------------------------------------------

class TransactionPatch(BaseModel):
    category: Optional[str] = Field(None, max_length=MAX_TEXT)
    notes: Optional[str] = Field(None, max_length=MAX_TEXT)


@router.patch("/transactions/{tx_id}")
async def update_transaction(tx_id: int, body: TransactionPatch):
    tx = await _transaction_or_404(tx_id)
    sent = body.model_fields_set
    category = body.category if "category" in sent else tx["category"]
    notes = body.notes if "notes" in sent else tx["notes"]
    return await svc.categorize_transaction(tx_id, category, notes)


class Share(BaseModel):
    person: str = Field(..., min_length=1, max_length=MAX_TEXT)
    amount: float = Field(..., gt=0)


class SplitBody(BaseModel):
    shares: List[Share] = Field(..., min_length=1)


@router.post("/transactions/{tx_id}/split")
async def split(tx_id: int, body: SplitBody):
    await _transaction_or_404(tx_id)
    try:
        await debts.split_transaction(tx_id, [(s.person, s.amount) for s in body.shares])
    except debts.DebtError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return await svc.get_transaction(tx_id)


class DebtPaymentBody(BaseModel):
    person: str = Field(..., min_length=1, max_length=MAX_TEXT)
    debt_type: Literal["lent", "returned", "borrowed", "repaid"]


@router.post("/transactions/{tx_id}/debt")
async def mark_debt_payment(tx_id: int, body: DebtPaymentBody):
    await _transaction_or_404(tx_id)
    try:
        await debts.record_debt_payment(tx_id, body.person, body.debt_type)
    except debts.DebtError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return await svc.get_transaction(tx_id)


class KindBody(BaseModel):
    kind: Optional[Literal["transfer"]] = None


@router.post("/transactions/{tx_id}/kind")
async def set_kind(tx_id: int, body: KindBody):
    """Mark as a transfer between own accounts (not counted), or undo that."""
    await _transaction_or_404(tx_id)
    return await svc.set_transfer_kind(tx_id, body.kind == "transfer")


# ---------------------------------------------------------------------------
# Debts and new entries
# ---------------------------------------------------------------------------

class IouBody(BaseModel):
    person: str = Field(..., min_length=1, max_length=MAX_TEXT)
    direction: Literal["owes_me", "i_owe"]
    amount: float = Field(..., gt=0)
    currency: Literal["UZS", "USD"]
    note: Optional[str] = Field(None, max_length=MAX_TEXT)


@router.post("/debts")
async def add_iou(body: IouBody):
    await debts.add_iou(body.person, body.direction, body.amount, body.currency,
                        body.note, _now().strftime(TIMESTAMP_FORMAT))
    return await debts.person_history(body.person)


class SettleBody(BaseModel):
    currency: Literal["UZS", "USD"]


@router.post("/debts/{person}/settle")
async def settle(person: str, body: SettleBody):
    """Record that the debt with *person* is paid off, without a transaction."""
    try:
        await debts.settle(person, body.currency, _now().strftime(TIMESTAMP_FORMAT))
    except debts.DebtError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return await debts.person_history(person)


# ---------------------------------------------------------------------------
# Budgets
# ---------------------------------------------------------------------------

MAX_BUDGET = 1e12  # sum; far above any real monthly limit


class BudgetBody(BaseModel):
    amount: Optional[float] = Field(None, ge=0, le=MAX_BUDGET)


@router.put("/budgets/{category:path}")
async def put_budget(category: str, body: BudgetBody):
    """Set a category's monthly limit (null or 0 removes it); any category name."""
    name = category.strip()
    if not name or len(name) > MAX_TEXT:
        raise HTTPException(status_code=400, detail="Category must be 1 to %d characters" % MAX_TEXT)
    await budgets.set_budget(name, body.amount)
    now = _now()
    return await budgets.budget_status(now.year, now.month, now.date())


class BalanceBody(BaseModel):
    amount: float = Field(..., ge=0)


@router.post("/balances/{account}")
async def set_balance(account: str, body: BalanceBody):
    """Set a cash account to what is really in the wallet (an uncounted adjustment)."""
    if account not in get_accounts():
        raise HTTPException(status_code=404, detail="Unknown account")
    try:
        await set_cash_balance(account, body.amount, _now().strftime(TIMESTAMP_FORMAT))
    except EntrySaveError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"balances": await reports.balances(get_accounts())}


class EntryBody(BaseModel):
    kind: Literal["expense", "income", "transfer", "exchange", "debt"]
    amount: float
    currency: Literal["UZS", "USD"]
    account: str
    to_account: Optional[str] = None
    to_amount: Optional[float] = None
    to_currency: Optional[Literal["UZS", "USD"]] = None
    category: Optional[str] = None
    description: Optional[str] = Field(None, max_length=MAX_TEXT)
    timestamp: Optional[str] = None
    person: Optional[str] = Field(None, max_length=MAX_TEXT)
    direction: Optional[Literal["owes_me", "i_owe"]] = None


@router.post("/entries")
async def add_entry(body: EntryBody):
    """Same rules as a typed bot entry: validated, cards matched, cash inserted."""
    try:
        entry = build_entry(body.model_dump(), get_accounts(), _now())
        saved = await save_entry(entry)
    except (AIEntryError, EntrySaveError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"transactions": saved}
