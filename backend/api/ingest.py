"""Public ingest endpoint for SMS alerts forwarded from the phone.

This is the only route meant to be reachable from the internet (through
Caddy), so it is guarded by a shared secret in ``INGEST_TOKEN``. With no
token configured the endpoint refuses everything.
"""

from __future__ import annotations

import hmac
import logging
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from backend import config
from backend.api.internal import notify_transaction
from backend.services.uzum_sms import ingest_sms

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ingest", tags=["ingest"])

MAX_SMS_LENGTH = 2000
_BEARER_PREFIX = "Bearer "


class SmsBody(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_SMS_LENGTH)


def _check_token(authorization: Optional[str]) -> None:
    expected = config.INGEST_TOKEN
    if not expected:
        raise HTTPException(status_code=503, detail="Ingest is not configured")

    supplied = ""
    if authorization and authorization.startswith(_BEARER_PREFIX):
        supplied = authorization[len(_BEARER_PREFIX):]

    if not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Invalid token")


@router.post("/sms")
async def ingest_sms_endpoint(
    body: SmsBody,
    authorization: Optional[str] = Header(None),
):
    """Store a forwarded Uzum SMS; notify the bot if it is a transaction."""
    _check_token(authorization)

    status, tx = await ingest_sms(body.text)
    if tx is None:
        return {"status": status, "transaction_id": None}

    # The SMS is already stored: a Telegram hiccup must not fail the request,
    # or the phone would see an error for data that was in fact saved.
    try:
        await notify_transaction(tx)
    except Exception:
        logger.exception("Failed to notify about tx %s", tx["id"])

    return {"status": status, "transaction_id": tx["id"]}
