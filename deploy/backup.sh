#!/usr/bin/env bash
# Nightly snapshot of the finance database, run ON THE SERVER by
# finance-backup.timer (installed by deploy.sh). Safe to run by hand:
#
#   /opt/finance/deploy/backup.sh
#
# Snapshots kept on this server protect against mistakes and corruption.
# When BOT_TOKEN and TELEGRAM_CHAT_ID are set (finance-backup.service reads
# them from /etc/finance/backend.env), each snapshot is also sent to the
# owner's Telegram chat as a silent file, so losing the server itself does
# not lose the data. Without them the snapshot stays on this server only.
# A failed send exits non-zero, so finance-alert@.service tells the owner.
set -euo pipefail

DB="${FINANCE_DB:-/var/lib/finance/finance.db}"
DIR="${FINANCE_BACKUP_DIR:-/var/lib/finance/backups}"
KEEP_DAYS="${FINANCE_BACKUP_KEEP_DAYS:-14}"

install -d -m 700 "$DIR"
out="$DIR/finance-$(date +%Y%m%d-%H%M%S).db"

# .backup takes a consistent copy even while the services are writing.
sqlite3 "$DB" ".backup '$out'"
gzip -9 "$out"
chmod 600 "$out.gz"

find "$DIR" -name 'finance-*.db.gz' -mtime +"$KEEP_DAYS" -delete
echo "backup written: $out.gz"

# The local snapshot is written and pruned above; the copy off the server
# comes last, so a failed send cannot cost the local one.
if [[ -z "${BOT_TOKEN:-}" || -z "${TELEGRAM_CHAT_ID:-}" ]]; then
  echo "BOT_TOKEN or TELEGRAM_CHAT_ID not set: this backup stays on this server only" >&2
  exit 0
fi

# The URL holds the bot token, so it goes in on stdin rather than in the
# argument list, which other processes on the host can read.
curl -fsS --max-time 120 -o /dev/null --config - \
  --form-string "chat_id=$TELEGRAM_CHAT_ID" \
  --form-string "disable_notification=true" \
  --form-string "caption=Finance backup $(date +%Y-%m-%d)" \
  -F "document=@$out.gz" <<EOF
url = "https://api.telegram.org/bot${BOT_TOKEN}/sendDocument"
EOF
echo "backup sent to Telegram"
