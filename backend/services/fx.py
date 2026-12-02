"""The official USD rate from the Central Bank of Uzbekistan, for net worth.

One small public JSON per call (no key). The rate changes once a day, so it is
cached; when the bank cannot be reached the last good rate is kept, and with
none at all the caller shows dollars separately instead of guessing.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any, Dict, Optional

import httpx

logger = logging.getLogger(__name__)

CBU_URL = "https://cbu.uz/uz/arkhiv-kursov-valyut/json/USD/"
CACHE_SECONDS = 6 * 3600
TIMEOUT_SECONDS = 5.0

_cache = None  # type: Optional[Dict[str, Any]]  # {"rate", "date", "at"}


def parse_cbu(payload: Any) -> Optional[Dict[str, Any]]:
    """{"rate": 12650.45, "date": "2026-12-03"} from the bank's JSON, or None."""
    try:
        item = payload[0]
        rate = float(item["Rate"])
        day = datetime.strptime(item["Date"], "%d.%m.%Y").strftime("%Y-%m-%d")
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return {"rate": rate, "date": day} if rate > 0 else None


async def _fetch() -> Any:
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        response = await client.get(CBU_URL)
        response.raise_for_status()
        return response.json()


async def usd_rate(now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """The cached rate if fresh, else a new one; the last good one if the bank fails."""
    global _cache
    moment = time.time() if now is None else now
    if _cache is not None and moment - _cache["at"] < CACHE_SECONDS:
        return {"rate": _cache["rate"], "date": _cache["date"]}
    try:
        parsed = parse_cbu(await _fetch())
    except (httpx.HTTPError, OSError, ValueError) as exc:
        logger.warning("CBU rate unavailable: %s", exc)
        parsed = None
    if parsed is not None:
        _cache = dict(parsed, at=moment)
        return parsed
    if _cache is not None:
        return {"rate": _cache["rate"], "date": _cache["date"]}
    return None
