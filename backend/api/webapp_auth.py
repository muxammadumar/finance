"""Authentication for the Telegram Mini App API.

Telegram passes the Mini App a signed ``initData`` string. The app sends it as
``Authorization: tma <initData>``; here the signature is checked with a key
derived from the bot token (https://core.telegram.org/bots/webapps
#validating-data-received-via-the-mini-app), the data must be recent, and the
user must be the owner.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any, Dict, Optional
from urllib.parse import parse_qsl

from fastapi import Header, HTTPException

from backend import config

# initData is minted when the user opens the app; a day covers a long session
# while keeping a leaked string from working for long.
MAX_AGE_SECONDS = 24 * 3600
_SCHEME = "tma "


class AuthError(Exception):
    pass


def verify_init_data(
    init_data: str,
    bot_token: str,
    owner_id: int,
    max_age: int = MAX_AGE_SECONDS,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Return the Telegram user from *init_data*, or raise AuthError."""
    if not init_data or not bot_token:
        raise AuthError("missing data")
    fields = dict(parse_qsl(init_data, keep_blank_values=True))
    received = fields.pop("hash", "")
    if not received:
        raise AuthError("missing hash")

    check = "\n".join("%s=%s" % (key, fields[key]) for key in sorted(fields))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received):
        raise AuthError("bad signature")

    try:
        auth_date = int(fields["auth_date"])
        user = json.loads(fields["user"])
        user_id = int(user["id"])
    except (KeyError, ValueError, TypeError):
        raise AuthError("malformed data")
    if (now or time.time()) - auth_date > max_age:
        raise AuthError("expired")
    if user_id != int(owner_id):
        raise AuthError("not the owner")
    return user


def require_owner(authorization: Optional[str] = Header(None)) -> Dict[str, Any]:
    """FastAPI dependency: the request must carry the owner's valid initData."""
    if not config.TELEGRAM_CHAT_ID or not authorization or not authorization.startswith(_SCHEME):
        raise HTTPException(status_code=401, detail="Open this from the Telegram bot.")
    try:
        return verify_init_data(
            authorization[len(_SCHEME):], config.BOT_TOKEN, int(config.TELEGRAM_CHAT_ID)
        )
    except AuthError:
        raise HTTPException(status_code=401, detail="Open this from the Telegram bot.")
