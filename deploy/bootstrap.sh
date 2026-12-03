#!/usr/bin/env bash
# One-time (idempotent) server setup. Run ON THE SERVER as root:
#
#   scp deploy/bootstrap.sh root@YOUR.VPS:/tmp/ && ssh root@YOUR.VPS bash /tmp/bootstrap.sh
#
# Clones the repo to /opt/finance, builds a venv, creates /etc/finance and
# /var/lib/finance, and installs the systemd units. It deliberately does NOT
# start anything: secrets and the Telegram .session file must be put in place
# first (see the message printed at the end).
set -euo pipefail

# The repo is public, so HTTPS needs no deploy key.
REPO="${FINANCE_REPO:-https://github.com/muxammadumar/finance.git}"
APP_DIR="${FINANCE_DIR:-/opt/finance}"
ENV_DIR=/etc/finance
STATE_DIR=/var/lib/finance

if [[ $(id -u) -ne 0 ]]; then
  echo "Run as root." >&2
  exit 1
fi

echo "==> Base packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git python3 python3-venv curl sqlite3

echo "==> Repo -> $APP_DIR"
if [[ -d "$APP_DIR/.git" ]]; then
  git -C "$APP_DIR" fetch --prune origin
  git -C "$APP_DIR" reset --hard origin/main
else
  git clone "$REPO" "$APP_DIR"
fi

echo "==> Python venv"
[[ -d "$APP_DIR/.venv" ]] || python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --quiet --disable-pip-version-check --upgrade pip
"$APP_DIR/.venv/bin/pip" install --quiet --disable-pip-version-check \
  -r "$APP_DIR/scraper/requirements.txt" -r "$APP_DIR/backend/requirements.txt"

echo "==> Directories and config"
install -d -m 700 "$ENV_DIR" "$STATE_DIR"
if [[ ! -f "$ENV_DIR/scraper.env" ]]; then
  install -m 600 "$APP_DIR/scraper/.env.example" "$ENV_DIR/scraper.env"
  cat >>"$ENV_DIR/scraper.env" <<EOF
DB_PATH=$STATE_DIR/finance.db
TELEGRAM_SESSION=$STATE_DIR/finance_session
BACKEND_URL=http://127.0.0.1:8000
EOF
fi
if [[ ! -f "$ENV_DIR/backend.env" ]]; then
  install -m 600 "$APP_DIR/backend/.env.example" "$ENV_DIR/backend.env"
  cat >>"$ENV_DIR/backend.env" <<EOF
DB_PATH=$STATE_DIR/finance.db
HOST=127.0.0.1
PORT=8000
EOF
fi
chmod 600 "$ENV_DIR"/*.env

echo "==> systemd units"
for unit in finance-backend.service finance-scraper.service finance-backup.service finance-backup.timer \
  finance-alert@.service; do
  install -m 644 "$APP_DIR/deploy/$unit" "/etc/systemd/system/$unit"
done
systemctl daemon-reload
systemctl enable finance-backend finance-scraper >/dev/null
# Nightly DB snapshot; harmless before the database exists (it just fails).
systemctl enable --now finance-backup.timer >/dev/null

cat <<EOF

Bootstrap done. Before starting:

  1. Fill in real values:   $ENV_DIR/scraper.env  $ENV_DIR/backend.env
  2. Copy the logged-in session to $STATE_DIR/finance_session.session
     (and optionally an existing finance.db to $STATE_DIR/finance.db)
  3. Stop any local copy of the scraper and backend first: Telegram rejects
     one session used from two places, and only one bot may poll.
  4. systemctl start finance-backend finance-scraper
     journalctl -u finance-scraper -u finance-backend -f

EOF
