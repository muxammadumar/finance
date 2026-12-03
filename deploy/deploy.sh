#!/usr/bin/env bash
# Deploy / redeploy. Run FROM YOUR LOCAL MACHINE at any path:
#
#   FINANCE_SERVER=root@1.2.3.4 ./deploy/deploy.sh
#
# CI runs this exact script (see .github/workflows/ci.yml), so a manual
# deploy and a CI deploy are the same code path.
#
# The server pulls from GitHub rather than receiving an rsync, so whatever is
# on the branch is what runs: no local working tree can leak into prod.
# Secrets live in /etc/finance/*.env, data and the Telegram session in
# /var/lib/finance; neither is touched here.
set -euo pipefail

SERVER="${FINANCE_SERVER:?Set FINANCE_SERVER, e.g. FINANCE_SERVER=root@1.2.3.4 $0}"
APP_DIR="${FINANCE_DIR:-/opt/finance}"
BRANCH="${FINANCE_BRANCH:-main}"
SERVICES="finance-backend finance-scraper"
UNITS="finance-backend.service finance-scraper.service finance-backup.service finance-backup.timer finance-alert@.service"

echo "==> Deploying $BRANCH to $SERVER:$APP_DIR"
# shellcheck disable=SC2029
ssh -o StrictHostKeyChecking=accept-new "$SERVER" "set -euo pipefail
  if [[ ! -d '$APP_DIR/.git' ]]; then
    echo 'ERROR: $APP_DIR is not a git checkout. Run deploy/bootstrap.sh first.' >&2
    exit 1
  fi
  cd '$APP_DIR'

  git fetch --prune origin
  git reset --hard 'origin/$BRANCH'
  echo \"    now at \$(git rev-parse --short HEAD) \$(git log -1 --format=%s)\"

  .venv/bin/pip install --quiet --disable-pip-version-check \
    -r scraper/requirements.txt -r backend/requirements.txt

  # Telegram Mini App: static build the backend serves under /app/.
  echo '    building webapp'
  (cd webapp && export NUXT_TELEMETRY_DISABLED=1 \
    && npm ci --no-audit --no-fund --loglevel=error >/dev/null \
    && npx nuxi generate >/dev/null)

  # Pick up unit-file changes without a separate manual step.
  changed=0
  for unit in $UNITS; do
    if ! cmp -s deploy/\$unit /etc/systemd/system/\$unit; then
      echo \"    \$unit changed, reinstalling\"
      install -m 644 deploy/\$unit /etc/systemd/system/\$unit
      changed=1
    fi
  done
  if [[ \$changed -eq 1 ]]; then systemctl daemon-reload; fi
  systemctl enable --quiet --now finance-backup.timer

  # Backend first: the scraper notifies it about each new transaction.
  systemctl restart $SERVICES
"

echo "==> Waiting for services to settle"
sleep 8

# The scraper has no HTTP endpoint, so its check is 'systemd still considers
# it running'. The backend also has to answer /health.
# shellcheck disable=SC2029
ssh "$SERVER" "set -euo pipefail
  failed=0
  for svc in $SERVICES; do
    if ! systemctl is-active --quiet \$svc; then
      echo \"FAILED: \$svc is not running. Last 40 log lines:\" >&2
      journalctl -u \$svc -n 40 --no-pager >&2
      failed=1
    fi
  done
  if ! curl -fsS --max-time 5 http://127.0.0.1:8000/health >/dev/null; then
    echo 'FAILED: backend /health did not answer' >&2
    failed=1
  fi
  if ! curl -fsS --max-time 5 http://127.0.0.1:8000/app/ >/dev/null; then
    echo 'FAILED: Mini App /app/ did not answer' >&2
    failed=1
  fi
  [[ \$failed -eq 0 ]] || exit 1
  systemctl status $SERVICES --no-pager --lines=3
"

echo
echo "Deploy finished."
