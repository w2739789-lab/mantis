#!/usr/bin/env bash
# Bootstrap development or production install on Ubuntu 22.04 LTS (amd64).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "ERROR: setup_linux.sh requires Linux (Ubuntu 22.04 amd64 recommended)." >&2
  exit 1
fi

ARCH="$(uname -m)"
if [[ "$ARCH" != "x86_64" && "$ARCH" != "amd64" ]]; then
  echo "ERROR: native timelock requires amd64/x86_64, found $ARCH." >&2
  exit 1
fi

if [[ -r /etc/os-release ]]; then
  # shellcheck disable=SC1091
  source /etc/os-release
  echo "Detected: ${PRETTY_NAME:-Linux}"
fi

PY="${PYTHON:-python3.10}"
if ! command -v "$PY" >/dev/null 2>&1; then
  PY=python3
fi

if ! command -v "$PY" >/dev/null 2>&1; then
  echo "ERROR: Python 3.10+ not found. On Ubuntu 22.04 run:" >&2
  echo "  sudo apt-get update && sudo apt-get install -y python3.10 python3.10-venv python3-pip git curl rsync" >&2
  exit 1
fi

PY_VERSION="$("$PY" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
PY_MAJOR="${PY_VERSION%%.*}"
PY_MINOR="${PY_VERSION#*.}"
if (( PY_MAJOR < 3 || (PY_MAJOR == 3 && PY_MINOR < 10) )); then
  echo "ERROR: need Python >= 3.10, found $PY_VERSION ($PY)" >&2
  exit 1
fi

if ! command -v git >/dev/null 2>&1 || ! command -v curl >/dev/null 2>&1; then
  echo "Installing base packages (requires sudo)..."
  sudo apt-get update
  sudo apt-get install -y python3.10 python3.10-venv python3-pip git curl rsync ca-certificates
fi

"$PY" -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
pip install --upgrade pip wheel
pip install -e '.[live,linux,dev]'

mkdir -p artifacts logs
touch logs/.gitkeep
chmod +x scripts/*.sh 2>/dev/null || true

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example."
else
  echo "Keeping existing .env"
fi

python scripts/merge_env_from_example.py
python scripts/configure_linux_env.py --force

echo ""
echo "Linux setup complete."
echo "Next steps:"
echo "  1. Edit .env with MANTIS_HOTKEY, R2 credentials, and MANTIS_DRY_RUN=false for live mode"
echo "  2. source .venv/bin/activate"
echo "  3. ./scripts/linux_preflight.sh"
echo "  4. python scripts/controlled_live_upload.py --confirm-hotkey \"\$MANTIS_HOTKEY\""
echo ""
echo "Production systemd install (from this directory):"
echo "  sudo APP_DIR=$ROOT SERVICE_USER=\$USER ./scripts/install_systemd.sh"
