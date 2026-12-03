"""Background jobs run next to the bot: the Sunday summary and missed-message retries.

python-telegram-bot's JobQueue needs an extra package (APScheduler), so these
are plain asyncio tasks started by backend/main.py once the bot runs and
cancelled on shutdown.

- Every Sunday at 20:00 Tashkent time the bot sends the week's summary. The
  last week sent is kept in ``bot_state``, so a restart never sends it twice.
  If the process was down at 20:00, the summary goes out when it starts
  again, but only within a day; a summary of a week long gone is noise.
- Every few minutes, card transactions whose bot message never went out
  (backend/services/missed.py) are announced again.

The time maths are pure functions of ``now``; the loops only sleep and call
them, and log and carry on after any error.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional
from zoneinfo import ZoneInfo

from backend.bot.fmt import HTML
from backend.bot.report_text import format_week
from backend.db.session import get_db
from backend.services import missed, weekly
from backend.services import transactions as tx_svc

logger = logging.getLogger(__name__)

TASHKENT = ZoneInfo("Asia/Tashkent")

SUMMARY_WEEKDAY = 6  # Sunday (Monday is 0)
SUMMARY_TIME = time(20, 0)
SUMMARY_GRACE = timedelta(hours=24)
# After a failed send, try again this soon rather than at next Sunday.
SUMMARY_RETRY_SECONDS = 10 * 60
LAST_SUMMARY_KEY = "weekly_summary_last_week"

RETRY_FIRST_DELAY_SECONDS = 30
RETRY_INTERVAL_SECONDS = 5 * 60
RETRY_BATCH = 10

# Indirection so tests can run the loops without waiting.
_sleep = asyncio.sleep


# ---------------------------------------------------------------------------
# Time maths
# ---------------------------------------------------------------------------

def _local(now: datetime) -> datetime:
    return now.astimezone(TASHKENT)


def _scheduled(monday: date) -> datetime:
    """When the summary of the week starting on *monday* is due."""
    day = monday + timedelta(days=SUMMARY_WEEKDAY)
    return datetime.combine(day, SUMMARY_TIME, tzinfo=TASHKENT)


def _latest_scheduled(now: datetime) -> datetime:
    """The latest summary time at or before *now*."""
    monday, _ = weekly.week_bounds(_local(now).date())
    at = _scheduled(monday)
    return at if at <= now else at - timedelta(days=weekly.DAYS_IN_WEEK)


def due_week(now: datetime, last_sent: Optional[str]) -> Optional[date]:
    """Monday of the week whose summary should go out now, or None.

    Due from Sunday 20:00 for SUMMARY_GRACE, unless that week (or a later
    one) was already sent. *last_sent* is the ISO Monday stored in bot_state.
    """
    at = _latest_scheduled(now)
    if now - at > SUMMARY_GRACE:
        return None
    monday = at.date() - timedelta(days=SUMMARY_WEEKDAY)
    if last_sent is not None and last_sent >= monday.isoformat():
        return None
    return monday


def next_run(now: datetime) -> datetime:
    """The first summary time strictly after *now*."""
    return _latest_scheduled(now) + timedelta(days=weekly.DAYS_IN_WEEK)


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

async def get_state(key: str) -> Optional[str]:
    async with get_db() as db:
        cursor = await db.execute("SELECT value FROM bot_state WHERE key = ?", (key,))
        row = await cursor.fetchone()
    return row["value"] if row else None


async def set_state(key: str, value: str) -> None:
    async with get_db() as db:
        await db.execute("INSERT OR REPLACE INTO bot_state (key, value) VALUES (?, ?)", (key, value))
        await db.commit()


# ---------------------------------------------------------------------------
# Weekly summary
# ---------------------------------------------------------------------------

async def send_due_summary(bot, chat_id: str, now: datetime) -> Optional[date]:
    """Send the summary if one is due; return its Monday, or None if none was due.

    The week is recorded only after Telegram accepted the message, so a
    failure (which propagates) leaves it to be sent on the next attempt.
    """
    monday = due_week(now, await get_state(LAST_SUMMARY_KEY))
    if monday is None:
        return None
    report = await weekly.week_report(monday)
    await bot.send_message(
        chat_id=int(chat_id), text=format_week(report, _local(now).date()), parse_mode=HTML
    )
    await set_state(LAST_SUMMARY_KEY, monday.isoformat())
    logger.info("Sent the weekly summary of %s", monday.isoformat())
    return monday


async def weekly_summary_loop(bot, chat_id: str) -> None:
    while True:
        delay = None  # type: Optional[float]
        try:
            await send_due_summary(bot, chat_id, datetime.now(timezone.utc))
        except Exception:
            logger.exception("Weekly summary failed; trying again in %d s", SUMMARY_RETRY_SECONDS)
            delay = SUMMARY_RETRY_SECONDS
        if delay is None:
            now = datetime.now(timezone.utc)
            delay = (next_run(now) - now).total_seconds()
        await _sleep(delay)


# ---------------------------------------------------------------------------
# Missed notifications
# ---------------------------------------------------------------------------

async def retry_missed(now: datetime, limit: int = RETRY_BATCH) -> int:
    """Announce up to *limit* missed transactions; return how many were sent.

    Stops at the first failure (or when the bot is not configured), so a
    Telegram outage costs one attempt per round, not a burst.
    """
    # Imported here: backend.api.internal imports the bot package, which
    # imports this module's neighbours; keep the import graph one-way.
    from backend.api.internal import notify_transaction

    sent = 0
    for tx_id in await missed.find_missed(now, limit):
        tx = await tx_svc.get_transaction(tx_id)
        if tx is None:
            continue
        logger.info("Retrying the missed notification for tx %s", tx_id)
        try:
            delivered = await notify_transaction(tx)
        except Exception:
            logger.warning("Retry for tx %s failed; will try again next round", tx_id, exc_info=True)
            break
        if not delivered:
            break
        sent += 1
    return sent


async def missed_notifications_loop(bot=None, chat_id: str = "") -> None:
    # Imported here for the same reason as in retry_missed.
    from backend.bot.notifications import send_budget_alerts_safely

    await _sleep(RETRY_FIRST_DELAY_SECONDS)
    while True:
        try:
            await retry_missed(datetime.now(timezone.utc))
        except Exception:
            logger.exception("Retrying missed notifications failed")
        # Entries added in the Mini App or typed to the bot pass no point that
        # checks budgets, so a crossed limit is caught here within one round.
        await send_budget_alerts_safely(bot, chat_id)
        await _sleep(RETRY_INTERVAL_SECONDS)


# ---------------------------------------------------------------------------
# Start / stop
# ---------------------------------------------------------------------------

def start(bot, chat_id: str) -> List[asyncio.Task]:
    """Start both loops; none when the bot or the owner's chat is not configured."""
    if bot is None or not chat_id:
        return []
    return [
        asyncio.create_task(weekly_summary_loop(bot, chat_id), name="weekly-summary"),
        asyncio.create_task(missed_notifications_loop(bot, chat_id), name="missed-notifications"),
    ]


async def stop(tasks: List[asyncio.Task]) -> None:
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
