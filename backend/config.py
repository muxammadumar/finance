import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the backend directory
_env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(_env_path)

DB_PATH = os.getenv("DB_PATH", "finance.db")
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))
# Shared secret for POST /api/ingest/sms. Empty disables the endpoint.
INGEST_TOKEN = os.getenv("INGEST_TOKEN", "")
