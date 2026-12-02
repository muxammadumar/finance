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
# Typed entries ("spent 20$ cash on dinner") are read by this model.
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "anthropic/claude-haiku-5.5")
# Public URL of the Mini App; the bot's menu button opens it. Empty = no button.
WEBAPP_URL = os.getenv("WEBAPP_URL", "")
