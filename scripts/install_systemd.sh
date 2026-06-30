#!/usr/bin/env bash
# Install systemd units for Ubuntu 22.04 VPS production deployment.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_DIR="${APP_DIR:-/opt/sn123_mantis_miner}"
SERVICE_USER="${SERVICE_USER:-ubuntu}"

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "ERROR: systemd install is for Linux VPS only." >&2
  exit 1
fi

if [[ "${EUID}" -ne 0 ]] && ! command -v sudo >/dev/null 2>&1; then
  echo "ERROR: run as root or with sudo available." >&2
  exit 1
fi

run_root() {
  if [[ "${EUID}" -eq 0 ]]; then
    "$@"
  else
    sudo "$@"
  fi
}

as_user() {
  if [[ "${EUID}" -eq 0 ]]; then
    sudo -u "$SERVICE_USER" "$@"
  else
    sudo -u "$SERVICE_USER" "$@"
  fi
}

APP_DIR="$(realpath -m "$APP_DIR")"
ROOT="$(realpath "$ROOT")"

echo "Installing MANTIS miner to APP_DIR=$APP_DIR SERVICE_USER=$SERVICE_USER"

if [[ "$APP_DIR" != "$ROOT" ]]; then
  run_root mkdir -p "$APP_DIR"
  run_root rsync -a \
    --exclude '.venv' \
    --exclude '.git' \
    --exclude '__pycache__' \
    --exclude '.pytest_cache' \
    --exclude 'artifacts/*.sqlite3' \
    --exclude 'artifacts/datalog.db' \
    "$ROOT/" "$APP_DIR/"
fi

run_root mkdir -p "$APP_DIR/artifacts" "$APP_DIR/logs"
run_root chown -R "$SERVICE_USER:$SERVICE_USER" "$APP_DIR"

if [[ ! -f "$APP_DIR/.env" ]]; then
  run_root cp "$APP_DIR/.env.example" "$APP_DIR/.env"
  echo "Created $APP_DIR/.env — edit credentials before starting services."
fi

PY="$APP_DIR/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  if command -v python3.10 >/dev/null 2>&1; then
    as_user python3.10 -m venv "$APP_DIR/.venv"
  else
    as_user python3 -m venv "$APP_DIR/.venv"
  fi
fi

as_user "$APP_DIR/.venv/bin/pip" install --upgrade pip wheel
as_user "$APP_DIR/.venv/bin/pip" install -e "$APP_DIR[live,linux]"

as_user "$APP_DIR/.venv/bin/python" "$APP_DIR/scripts/merge_env_from_example.py" --env "$APP_DIR/.env" --example "$APP_DIR/.env.example"
as_user "$APP_DIR/.venv/bin/python" "$APP_DIR/scripts/configure_linux_env.py" --force --env "$APP_DIR/.env" --example "$APP_DIR/.env.example"
run_root chown "$SERVICE_USER:$SERVICE_USER" "$APP_DIR/.env"

render_unit() {
  local src="$1"
  local dest="$2"
  sed \
    -e "s|@APP_DIR@|$APP_DIR|g" \
    -e "s|@SERVICE_USER@|$SERVICE_USER|g" \
    "$src" >"$dest"
}

SYSTEMD_SRC="$APP_DIR/deployment/systemd"
for unit in mantis-data-worker.service mantis-miner.service \
  mantis-data-worker-health.service mantis-miner-health.service \
  mantis-data-worker-health.timer mantis-miner-health.timer; do
  render_unit "$SYSTEMD_SRC/$unit.in" "/tmp/$unit"
  run_root cp "/tmp/$unit" "/etc/systemd/system/$unit"
done

run_root systemctl daemon-reload
run_root systemctl enable mantis-data-worker.service mantis-miner.service \
  mantis-data-worker-health.timer mantis-miner-health.timer

cat <<EOF

Installed systemd units for $APP_DIR

1. Edit credentials:
     nano $APP_DIR/.env

2. Verify environment (as $SERVICE_USER):
     sudo -u $SERVICE_USER $APP_DIR/.venv/bin/python $APP_DIR/scripts/production_env_check.py --live --text --check-dns

3. Start services (data worker first, then miner):
     sudo systemctl start mantis-data-worker.service
     sudo systemctl start mantis-data-worker-health.timer
     # wait for cache population, then:
     sudo -u $SERVICE_USER $APP_DIR/.venv/bin/python $APP_DIR/scripts/check_data_freshness.py --require-all-candles
     sudo systemctl start mantis-miner.service
     sudo systemctl start mantis-miner-health.timer

4. Monitor:
     journalctl -u mantis-data-worker.service -f
     journalctl -u mantis-miner.service -f
     sudo -u $SERVICE_USER $APP_DIR/.venv/bin/python $APP_DIR/scripts/monitor_status.py --text

EOF
