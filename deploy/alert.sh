#!/usr/bin/env bash
# Tell the owner on Telegram that a finance service failed and stopped.
# Run ON THE SERVER by finance-alert@.service, which finance-backend,
# finance-scraper and finance-backup name in OnFailure=. By hand:
#
#   BOT_TOKEN=... TELEGRAM_CHAT_ID=... /opt/finance/deploy/alert.sh finance-scraper.service
#
# It calls the Bot API directly rather than through the backend, because the
# backend may be the service that failed. No log lines go into the message
# (they can hold bank data); it only says where to look.
set -euo pipefail

unit="${1:?Usage: $0 UNIT}"

if [[ -z "${BOT_TOKEN:-}" || -z "${TELEGRAM_CHAT_ID:-}" ]]; then
  echo "BOT_TOKEN and TELEGRAM_CHAT_ID must be set to send the alert for $unit" >&2
  exit 1
fi

text="$unit failed on $(hostname) and is not running.

To look: journalctl -u $unit -n 50"

# The URL holds the bot token, so it goes in on stdin rather than in the
# argument list, which other processes on the host can read.
curl -fsS --max-time 30 -o /dev/null --config - \
  --form-string "chat_id=$TELEGRAM_CHAT_ID" \
  --form-string "text=$text" <<EOF
url = "https://api.telegram.org/bot${BOT_TOKEN}/sendMessage"
EOF
