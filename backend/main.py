"""Entry point: run FastAPI + Telegram bot side by side.

Usage::

    python -m backend.main
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Ensure the project root is on sys.path so ``backend.*`` imports work
# regardless of how the module is invoked.
_project_root = str(Path(__file__).resolve().parent.parent)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from backend import config  # noqa: E402
from backend.api.router import router as api_router  # noqa: E402
from backend.api.internal import set_bot  # noqa: E402
from backend.db.session import run_migrations  # noqa: E402
from backend.services.transfers import link_all_transfers  # noqa: E402
from backend.bot.handlers import BOT_COMMANDS  # noqa: E402
from backend import webapp_static  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
# httpx logs every request URL at INFO, and Telegram API URLs contain the
# bot token (api.telegram.org/bot<TOKEN>/...). Keep it out of the journal.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------

app = FastAPI(title="Finance Tracker API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
# The Telegram Mini App's static files under /app/ (data comes from /api/app).
app.include_router(webapp_static.router)


@app.get("/health")
async def health():
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Telegram bot setup
# ---------------------------------------------------------------------------

async def _set_menu_button(bot) -> None:
    """Make the chat's menu button open the Mini App (when WEBAPP_URL is set)."""
    if not config.WEBAPP_URL:
        return
    from telegram import MenuButtonWebApp, WebAppInfo

    try:
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(text="Finance", web_app=WebAppInfo(url=config.WEBAPP_URL))
        )
    except Exception:
        # The bot works without it; the app just isn't one tap away.
        logger.exception("Could not set the Mini App menu button")


def _build_bot_app():
    """Build and return a ``telegram.ext.Application`` (or None)."""
    token = config.BOT_TOKEN
    if not token:
        logger.warning("BOT_TOKEN not set -- Telegram bot disabled")
        return None

    from telegram.ext import ApplicationBuilder
    from backend.bot.handlers import register_handlers

    application = ApplicationBuilder().token(token).build()
    register_handlers(application)

    # Expose the bot instance to the internal notify endpoint
    set_bot(application.bot, config.TELEGRAM_CHAT_ID)

    return application


# ---------------------------------------------------------------------------
# Combined runner
# ---------------------------------------------------------------------------

async def _run() -> None:
    """Start both the ASGI server and the Telegram bot polling loop."""

    # Run DB migrations (idempotent)
    await run_migrations()

    # Link card-to-card transfer pairs that arrived while the backend was
    # down (idempotent; normally a no-op).
    linked = await link_all_transfers()
    if linked:
        logger.info("Linked %d transfer pair(s) at startup", linked)

    bot_app = _build_bot_app()

    # Initialise the bot application (opens HTTP session etc.)
    if bot_app is not None:
        await bot_app.initialize()
        await bot_app.start()
        await bot_app.updater.start_polling(drop_pending_updates=True)
        await bot_app.bot.set_my_commands(BOT_COMMANDS)
        await _set_menu_button(bot_app.bot)
        logger.info("Telegram bot started (polling)")

    # Start uvicorn as an async server
    uvi_config = uvicorn.Config(
        app,
        host=config.HOST,
        port=config.PORT,
        log_level="info",
    )
    server = uvicorn.Server(uvi_config)

    # uvicorn installs its own signal handlers; we override to also shut
    # down the bot cleanly.
    loop = asyncio.get_running_loop()
    shutdown_event = asyncio.Event()

    def _signal_handler():
        shutdown_event.set()
        server.should_exit = True

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _signal_handler)

    try:
        await server.serve()
    finally:
        if bot_app is not None:
            logger.info("Shutting down Telegram bot...")
            await bot_app.updater.stop()
            await bot_app.stop()
            await bot_app.shutdown()


def main():
    asyncio.run(_run())


if __name__ == "__main__":
    main()
