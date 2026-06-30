#!/usr/bin/env bash
# Run local Linux VPS readiness checks before live mining (non-destructive).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "ERROR: linux_preflight.sh requires Linux." >&2
  exit 1
fi

ARCH="$(uname -m)"
if [[ "$ARCH" != "x86_64" && "$ARCH" != "amd64" ]]; then
  echo "ERROR: native timelock requires amd64/x86_64, found $ARCH." >&2
  exit 1
fi

if [[ ! -d .venv ]]; then
  echo "ERROR: .venv not found. Run ./scripts/setup_linux.sh first." >&2
  exit 1
fi

# shellcheck disable=SC1091
source .venv/bin/activate

python scripts/merge_env_from_example.py
python scripts/configure_linux_env.py --force
chmod +x scripts/*.sh 2>/dev/null || true

echo "==> production env check (live + DNS + data cache)"
python scripts/production_env_check.py --live --text --check-dns --require-data-cache

echo ""
echo "==> cache freshness"
python scripts/check_data_freshness.py --require-all-candles || {
  echo "Cache is empty or stale. Start the data worker first:" >&2
  echo "  python scripts/update_data_once.py" >&2
  echo "  # or: systemctl start mantis-data-worker.service" >&2
  exit 2
}

echo ""
echo "Linux preflight passed."
