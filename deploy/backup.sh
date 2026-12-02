#!/usr/bin/env bash
# Nightly snapshot of the finance database, run ON THE SERVER by
# finance-backup.timer (installed by deploy.sh). Safe to run by hand:
#
#   /opt/finance/deploy/backup.sh
#
# Snapshots stay on this server, so they protect against mistakes and
# corruption, not against losing the server itself.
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
