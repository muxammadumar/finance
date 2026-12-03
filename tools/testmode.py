"""Local test mode for the Mini App: open it in a browser without Telegram.

Runs the API and the built app on 127.0.0.1 against a throwaway COPY of a
database, with a bot token invented for this run, and prints app URLs that
carry initData signed with that token. The backend's auth code is untouched:
it checks the signature exactly as in production, against a token that exists
only in this process. Nothing here ships a bypass.

    # synthetic data: six months, fake cards, fake people, budgets
    python -m tools.testmode --seed

    # a copy of a server backup
    scp bandly:/var/lib/finance/backups/finance-<stamp>.db.gz .testmode/
    python -m tools.testmode --copy-of .testmode/finance-<stamp>.db.gz

The working copy lives in .testmode/ (git-ignored) and is replaced on every
run, so flows can be clicked freely. Build the app first, as deploy does
(cd webapp && npx nuxi generate), or run `npm run dev`, whose proxy points at
port 8000.
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import hashlib
import hmac
import json
import os
import random
import secrets
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote, urlencode

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORK_DB = PROJECT_ROOT / ".testmode" / "finance.db"
HOST = "127.0.0.1"
DEFAULT_PORT = 8000
# Not a real Telegram user; the backend only compares it with TELEGRAM_CHAT_ID.
TEST_OWNER_ID = 1000001
# Where the live database sits on the server; a test run never opens it.
PROTECTED_DIRS = (Path("/var/lib/finance"),)
CASH_ACCOUNTS = ("Cash UZS:Cash in sum", "Cash USD:Cash in dollars")
TELEGRAM_VERSION = "8.0"
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M"

# Telegram's default iOS palettes, so contrast checks see what the phone shows.
# telegram-web-app.js turns these into the --tg-theme-* CSS variables.
THEMES = {
    "light": {
        "bg_color": "#ffffff",
        "text_color": "#000000",
        "hint_color": "#8e8e93",
        "link_color": "#007aff",
        "button_color": "#007aff",
        "button_text_color": "#ffffff",
        "secondary_bg_color": "#efeff4",
        "header_bg_color": "#f8f8f8",
        "accent_text_color": "#007aff",
        "section_bg_color": "#ffffff",
        "section_header_text_color": "#6d6d72",
        "section_separator_color": "#c8c7cc",
        "subtitle_text_color": "#8e8e93",
        "destructive_text_color": "#ff3b30",
        "bottom_bar_bg_color": "#f2f2f2",
    },
    "dark": {
        "bg_color": "#000000",
        "text_color": "#ffffff",
        "hint_color": "#98989e",
        "link_color": "#3e88f7",
        "button_color": "#3e88f7",
        "button_text_color": "#ffffff",
        "secondary_bg_color": "#1c1c1d",
        "header_bg_color": "#1a1a1a",
        "accent_text_color": "#3e88f7",
        "section_bg_color": "#2c2c2e",
        "section_header_text_color": "#8d8e93",
        "section_separator_color": "#545458",
        "subtitle_text_color": "#98989e",
        "destructive_text_color": "#eb5545",
        "bottom_bar_bg_color": "#1d1d1d",
    },
}


class TestModeError(Exception):
    pass


# ---------------------------------------------------------------------------
# initData
# ---------------------------------------------------------------------------

def make_bot_token() -> str:
    """A token shaped like Telegram's that no bot has."""
    return "%d:TESTMODE-%s" % (secrets.randbelow(10 ** 9), secrets.token_urlsafe(24))


def sign_init_data(bot_token: str, user_id: int, auth_date: Optional[int] = None) -> str:
    """Build initData the way Telegram does (HMAC over the sorted fields)."""
    fields = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "query_id": "TESTMODE",
        "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")),
    }
    check = "\n".join("%s=%s" % (key, fields[key]) for key in sorted(fields))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    signed = dict(fields, hash=hmac.new(secret, check.encode(), hashlib.sha256).hexdigest())
    return urlencode(signed)


def app_url(port: int, init_data: str, theme: str) -> str:
    """URL whose hash telegram-web-app.js reads as if Telegram opened it."""
    params = (
        ("tgWebAppData", init_data),
        ("tgWebAppVersion", TELEGRAM_VERSION),
        ("tgWebAppPlatform", "ios"),
        ("tgWebAppThemeParams", json.dumps(THEMES[theme], separators=(",", ":"))),
    )
    fragment = "&".join("%s=%s" % (key, quote(value, safe="")) for key, value in params)
    return "http://%s:%d/app/#%s" % (HOST, port, fragment)


# ---------------------------------------------------------------------------
# The working copy
# ---------------------------------------------------------------------------

def check_source(source: Path, work_db: Path) -> Path:
    """Refuse anything that could be the live database or the copy itself."""
    resolved = source.resolve()
    if not resolved.is_file():
        raise TestModeError("No such file: %s" % source)
    for protected in PROTECTED_DIRS:
        if resolved == protected or protected in resolved.parents:
            raise TestModeError("Refusing %s: copy a backup off the server first." % protected)
    if resolved == work_db.resolve():
        raise TestModeError("The source is the working copy itself.")
    return resolved


def copy_database(source: Path, work_db: Path = WORK_DB) -> Path:
    """Fresh working copy of *source* (plain SQLite or a .gz backup)."""
    source = check_source(source, work_db)
    _reset(work_db)
    if source.suffix == ".gz":
        with gzip.open(source, "rb") as packed, open(work_db, "wb") as out:
            shutil.copyfileobj(packed, out)
        return work_db
    # Read-only open plus the backup API: a consistent copy, the source untouched.
    src = sqlite3.connect("file:%s?mode=ro" % source, uri=True)
    dst = sqlite3.connect(str(work_db))
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    return work_db


def _reset(work_db: Path) -> None:
    work_db.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        Path(str(work_db) + suffix).unlink(missing_ok=True)


def derive_accounts(db_path: Path) -> str:
    """ACCOUNTS for the copy: its cards (labelled by their digits) plus cash."""
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT DISTINCT card FROM transactions WHERE card LIKE '***%' ORDER BY card"
        ).fetchall()
    finally:
        conn.close()
    cards = ["%s:Card %s" % (card, card[3:]) for (card,) in rows]
    return ",".join(cards + list(CASH_ACCOUNTS))


# ---------------------------------------------------------------------------
# Synthetic data
# ---------------------------------------------------------------------------

SEED_CARDS = ("***0001", "***0002")
SEED_MONTHS = 6
SEED_SALARY_DAY = 5
SEED_SALARY = 12_000_000
# (category, merchants, min and max amount in UZS, chance per day)
SEED_SPENDING = (
    ("Food & Cafes", ("Cafe Alpha", "Burger Point", "Tea House"), 40_000, 180_000, 0.7),
    ("Groceries", ("Market One", "Corner Shop"), 60_000, 400_000, 0.4),
    ("Taxi", ("City Taxi",), 15_000, 60_000, 0.5),
    ("Shopping", ("Mall Store", "Online Shop"), 100_000, 900_000, 0.08),
    ("Bills & Utilities", ("Power Co", "Mobile Op"), 80_000, 300_000, 0.05),
)
# Paid once a month on the same day, so the Stats tab finds regular payments:
# (merchant, category, amount in UZS, day of month)
SEED_REGULAR = (
    ("STREAMING SERVICE", "Subscriptions", 89_000, 14),
    ("INTERNET PROVIDER", "Mobile & Internet", 150_000, 3),
)
# Monthly limits in UZS; Taxi's is tight so one bar shows "over" early on.
SEED_BUDGETS = (("Food & Cafes", 2_500_000), ("Groceries", 1_500_000), ("Taxi", 60_000))
# Cash dollars spent this month: (category, merchant, amount in USD, day)
SEED_USD_SPENDING = (("Food & Cafes", "Dinner", 25, 1), ("Shopping", "Market stall", 60, 2))
# Payments today the bot has not filed yet, so Home shows "needs a category":
# (merchant, amount in UZS, hour)
SEED_UNCATEGORIZED = (("Kiosk 24", 18_000, 9), ("Pharmacy Plus", 64_000, 10))
SEED_CARD_BALANCES = (3_400_000, 760_000)
SEED_CASH_USD = 800
SEED_DEBTS = (("Friend A", 250_000, "lunch"), ("Friend B", -40_000, "taxi"))


def _first_of_month_back(today: datetime, months: int) -> datetime:
    index = today.year * 12 + today.month - 1 - months
    return today.replace(year=index // 12, month=index % 12 + 1, day=1)


def seed_rows(today: datetime, rng: random.Random) -> List[Tuple]:
    """Transactions from SEED_MONTHS months ago up to *today* (amounts in tiyin)."""
    day = _first_of_month_back(today, SEED_MONTHS - 1)
    rows = []  # type: List[Tuple]
    while day.date() <= today.date():
        if day.day == SEED_SALARY_DAY:
            rows.append(_row("credit", SEED_SALARY, SEED_CARDS[0], "Employer", day, "Salary"))
        for merchant, category, amount, pay_day in SEED_REGULAR:
            if day.day == pay_day:
                rows.append(_row("debit", amount, SEED_CARDS[0], merchant, day, category))
        for category, merchants, low, high, chance in SEED_SPENDING:
            if rng.random() < chance:
                amount = rng.randrange(low, high, 1_000)
                rows.append(_row("debit", amount, rng.choice(SEED_CARDS), rng.choice(merchants), day, category))
        day += timedelta(days=1)
    return rows


def _row(tx_type: str, amount: int, card: str, merchant: str, day: datetime, category: str) -> Tuple:
    stamp = day.replace(hour=12, minute=0).strftime(TIMESTAMP_FORMAT)
    return (tx_type, "Seed", amount * 100, "UZS", card, merchant, stamp, "seed", category)


def seed_database(work_db: Path = WORK_DB, today: Optional[datetime] = None, seed: int = 1) -> Path:
    """Fresh synthetic database at *work_db* with the full current schema."""
    from scraper import db as scraper_db

    now = today or datetime.now()
    _reset(work_db)
    scraper_db.init_db(str(work_db))
    migrate(work_db)
    stamp = now.strftime(TIMESTAMP_FORMAT)
    conn = sqlite3.connect(str(work_db))
    try:
        conn.executemany(
            "INSERT INTO transactions (type, description, amount, currency, card, merchant, "
            "timestamp, raw_message, category) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            seed_rows(now, random.Random(seed)),
        )
        # Card balances as a bank would report them, and some dollars in cash.
        for card, balance in zip(SEED_CARDS, SEED_CARD_BALANCES):
            conn.execute(
                "UPDATE transactions SET balance = ? WHERE id = "
                "(SELECT id FROM transactions WHERE card = ? ORDER BY timestamp DESC, id DESC LIMIT 1)",
                (balance * 100, card),
            )
        conn.execute(
            "INSERT INTO transactions (type, description, amount, currency, card, merchant, timestamp, "
            "raw_message, kind, category) VALUES ('credit', 'Seed', ?, 'USD', 'Cash USD', 'Balance set', ?, "
            "'seed', 'adjustment', 'Balance adjustment')",
            (SEED_CASH_USD * 100, stamp),
        )
        conn.executemany(
            "INSERT INTO transactions (type, description, amount, currency, card, merchant, timestamp, "
            "raw_message, category) VALUES ('debit', 'Seed', ?, 'USD', 'Cash USD', ?, ?, 'seed', ?)",
            [
                (amount * 100, merchant, now.replace(day=day, hour=12, minute=0).strftime(TIMESTAMP_FORMAT), category)
                for category, merchant, amount, day in SEED_USD_SPENDING if day <= now.day
            ],
        )
        conn.executemany(
            "INSERT INTO transactions (type, description, amount, currency, card, merchant, timestamp, "
            "raw_message) VALUES ('debit', 'Seed', ?, 'UZS', ?, ?, ?, 'seed')",
            [
                (amount * 100, SEED_CARDS[0], merchant, now.replace(hour=hour, minute=0).strftime(TIMESTAMP_FORMAT))
                for merchant, amount, hour in SEED_UNCATEGORIZED
            ],
        )
        conn.executemany(
            "INSERT INTO budgets (category, amount) VALUES (?, ?)",
            [(category, amount * 100) for category, amount in SEED_BUDGETS],
        )
        conn.executemany(
            "INSERT INTO debt_entries (person, amount, currency, note, timestamp) VALUES (?, ?, 'UZS', ?, ?)",
            [(person, amount * 100, note, stamp) for person, amount, note in SEED_DEBTS],
        )
        conn.commit()
    finally:
        conn.close()
    return work_db


def migrate(work_db: Path) -> None:
    """Bring *work_db* to the backend's current schema."""
    previous = os.environ.get("DB_PATH")
    os.environ["DB_PATH"] = str(work_db)
    try:
        from backend.db.session import run_migrations

        asyncio.run(run_migrations())
    finally:
        if previous is None:
            os.environ.pop("DB_PATH", None)
        else:
            os.environ["DB_PATH"] = previous


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def test_env(work_db: Path, bot_token: str, accounts: str) -> Dict[str, str]:
    """Every setting that could reach a real service, pinned for this run.

    load_dotenv() never overrides variables already set, so backend/.env (which
    may hold the real bot token) cannot leak into these keys.
    """
    return {
        "DB_PATH": str(work_db),
        "BOT_TOKEN": bot_token,
        "TELEGRAM_CHAT_ID": str(TEST_OWNER_ID),
        "ACCOUNTS": accounts,
        "INGEST_TOKEN": "",
        "OPENROUTER_API_KEY": "",
        "WEBAPP_URL": "",
    }


def _parse(argv: Optional[Iterable[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m tools.testmode", description="Mini App test mode")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--copy-of", type=Path, help="a database file or .db.gz backup to copy")
    source.add_argument("--seed", action="store_true", help="synthetic data instead of a copy")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    return parser.parse_args(None if argv is None else list(argv))


def main(argv: Optional[Iterable[str]] = None) -> int:
    args = _parse(argv)
    try:
        work_db = seed_database() if args.seed else copy_database(args.copy_of)
    except TestModeError as exc:
        print("testmode: %s" % exc, file=sys.stderr)
        return 2

    bot_token = make_bot_token()
    os.environ.update(test_env(work_db, bot_token, derive_accounts(work_db)))
    migrate(work_db)

    # Imported only now: backend.config reads the environment at import time.
    # The bot is never started (that happens in backend.main.main, not here).
    import uvicorn
    from backend.main import app

    init_data = sign_init_data(bot_token, TEST_OWNER_ID)
    print("\nTest mode on %s (a copy, replaced on the next run)" % work_db)
    for theme in THEMES:
        print("  %-5s %s" % (theme, app_url(args.port, init_data, theme)))
    print("Links expire in 24h; restart for fresh ones.\n", flush=True)
    uvicorn.run(app, host=HOST, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
