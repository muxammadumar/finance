import logging
import os
from urllib.request import urlopen, Request
from urllib.error import URLError
import json
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo

from telethon import TelegramClient, events
from scraper.parser import parse_message
from scraper import db

logger = logging.getLogger(__name__)

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
TASHKENT = ZoneInfo("Asia/Tashkent")


def _ignored_cards() -> set:
    """Cards not to track, from IGNORED_CARDS ("***1234,***5678")."""
    return {c.strip() for c in os.getenv("IGNORED_CARDS", "").split(",") if c.strip()}


async def process_message(db_path: str, message) -> None:
    """Process a single Telegram message: save raw, parse, save transaction."""
    text = message.text
    if not text:
        return

    msg_id = message.id
    chat_id = message.chat_id

    try:
        # Skip if already processed (handles re-runs gracefully)
        if db.is_message_processed(db_path, msg_id, chat_id):
            return

        # Try to parse as a transaction
        parsed = parse_message(text)
        if parsed and parsed["card"] in _ignored_cards():
            # Kept as a raw message so the history position stays right,
            # but not tracked as a transaction.
            logger.info("[skip] Message #%d is for ignored card %s", msg_id, parsed["card"])
            parsed = None

        # Convert amounts to tiyin (integer) before saving
        transaction_data = None
        if parsed:
            transaction_data = dict(parsed)
            transaction_data["amount"] = int(round(transaction_data["amount"] * 100))
            if transaction_data.get("balance") is not None:
                transaction_data["balance"] = int(round(transaction_data["balance"] * 100))

        # Atomically save raw message and transaction together
        db.save_message_and_transaction(
            db_path, text, telegram_message_id=msg_id,
            chat_id=chat_id, transaction_data=transaction_data,
        )

        if parsed:
            logger.info(
                "[txn] %s | %s %.2f %s | card %s | %s",
                parsed["type"].upper(),
                "+" if parsed["type"] == "credit" else "-",
                parsed["amount"],
                parsed["currency"],
                parsed["card"] or "n/a",
                parsed["timestamp"],
            )
            # Notify backend so the bot can ask for categorization
            _notify_backend(db_path, msg_id, chat_id)
        else:
            logger.info("[skip] Message #%d is not a known transaction format, saved to raw_messages only", msg_id)
    except Exception:
        logger.exception("Failed to process message #%d, skipping", msg_id)


def parse_track_from(value: Optional[str]) -> Optional[datetime]:
    """Parse TRACK_FROM ("YYYY-MM-DD") as midnight Tashkent time.

    Empty or unset means no limit (None). Anything else raises ValueError.
    """
    if value is None or not value.strip():
        return None
    return datetime.strptime(value.strip(), "%Y-%m-%d").replace(tzinfo=TASHKENT)


async def fetch_history(
    client: TelegramClient,
    db_path: str,
    bot_username: str,
    since: Optional[datetime] = None,
) -> int:
    """
    Fetch historical messages from the bot chat.

    On an empty database only messages from *since* on are fetched (all of
    them when *since* is None); otherwise fetching resumes after the last
    stored message. Returns the number of messages processed.
    """
    logger.info("Fetching historical messages from @%s ...", bot_username)

    entity = await client.get_entity(bot_username)
    chat_id = entity.id

    # Use high-water-mark so subsequent runs only fetch new messages
    last_id = db.get_last_message_id(db_path, chat_id)
    iter_kwargs = {"entity": entity, "reverse": True}
    if last_id is not None:
        iter_kwargs["min_id"] = last_id
        logger.info("Resuming from message id %d", last_id)
    elif since is not None:
        # With reverse=True, offset_date means "messages after this date".
        iter_kwargs["offset_date"] = since
        logger.info("Fetching messages since %s", since.isoformat())

    count = 0

    async for message in client.iter_messages(**iter_kwargs):
        if since is not None and message.date < since:
            continue
        await process_message(db_path, message)
        count += 1
        if count % 100 == 0:
            logger.info("  ... processed %d historical messages so far", count)

    logger.info("History complete: %d messages processed", count)
    return count


async def start_listener(client: TelegramClient, db_path: str, bot_username: str) -> None:
    """
    Register a handler for new incoming messages from the bot chat,
    then run the client until disconnected.
    """
    entity = await client.get_entity(bot_username)
    chat_id = entity.id

    @client.on(events.NewMessage(chats=chat_id))
    async def on_new_message(event):
        logger.info("New message received from @%s", bot_username)
        await process_message(db_path, event.message)

    logger.info("Listening for new messages from @%s (chat_id=%d) ...", bot_username, chat_id)
    logger.info("Press Ctrl+C to stop.")

    await client.run_until_disconnected()


def _notify_backend(db_path: str, msg_id: int, chat_id: int) -> None:
    """Send a fire-and-forget POST to the backend to trigger bot notification."""
    try:
        # Find the transaction ID from the raw message
        conn = db.get_connection(db_path)
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT t.id FROM transactions t "
                "JOIN raw_messages r ON t.raw_message_id = r.id "
                "WHERE r.telegram_message_id = ? AND r.chat_id = ?",
                (msg_id, chat_id),
            )
            row = cursor.fetchone()
        finally:
            conn.close()

        if not row:
            return

        tx_id = row[0]
        data = json.dumps({"transaction_id": tx_id}).encode()
        req = Request(
            "{}/api/internal/notify".format(BACKEND_URL),
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urlopen(req, timeout=5)
        logger.info("[notify] Backend notified about transaction #%d", tx_id)
    except (URLError, OSError) as exc:
        # Also an HTTP error, e.g. 502 when Telegram is down.
        logger.warning("[notify] Could not notify the backend (%s); it will retry the notification itself", exc)
    except Exception:
        logger.warning("[notify] Failed to notify the backend; it will retry the notification itself")
