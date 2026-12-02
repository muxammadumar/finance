"""REST endpoints for transaction CRUD."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.services import transactions as svc

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


# -- request / response schemas ---------------------------------------------

class PatchBody(BaseModel):
    category: str
    notes: Optional[str] = None


# -- routes ------------------------------------------------------------------

@router.get("/uncategorized")
async def list_uncategorized():
    """Return transactions that have no category assigned."""
    rows = await svc.get_uncategorized()
    return {"transactions": rows, "count": len(rows)}


@router.get("")
async def list_transactions(
    type: Optional[str] = None,
    card: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    page: int = 1,
    per_page: int = 25,
):
    """List transactions with optional filters and pagination."""
    rows, total = await svc.get_transactions(
        tx_type=type,
        card=card,
        date_from=date_from,
        date_to=date_to,
        page=page,
        per_page=per_page,
    )
    return {
        "transactions": rows,
        "total": total,
        "page": page,
        "per_page": per_page,
    }


@router.get("/{tx_id}")
async def get_transaction(tx_id: int):
    """Return a single transaction by id."""
    row = await svc.get_transaction(tx_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return row


@router.patch("/{tx_id}")
async def update_transaction(tx_id: int, body: PatchBody):
    """Update category and notes on a transaction."""
    row = await svc.categorize_transaction(tx_id, body.category, body.notes)
    if row is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return row
