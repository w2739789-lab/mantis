#!/usr/bin/env bash
# End-to-end competitiveness checklist for Linux VPS (non-destructive).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ ! -d .venv ]]; then
  echo "ERROR: run ./scripts/setup_linux.sh first." >&2
  exit 1
fi

# shellcheck disable=SC1091
source .venv/bin/activate

HOTKEY="${MANTIS_HOTKEY:-}"
if [[ -z "$HOTKEY" ]] && [[ -f .env ]]; then
  HOTKEY="$(grep '^MANTIS_HOTKEY=' .env | head -1 | cut -d= -f2-)"
fi
if [[ -z "$HOTKEY" ]]; then
  echo "ERROR: set MANTIS_HOTKEY in .env" >&2
  exit 1
fi

echo "==> 1/8 Merge env + production preflight"
python scripts/merge_env_from_example.py
python scripts/production_env_check.py --live --text --check-dns --require-data-cache || PREFLIGHT_RC=$?
PREFLIGHT_RC="${PREFLIGHT_RC:-0}"

echo ""
echo "==> 2/8 Data worker health"
if systemctl is-active --quiet mantis-data-worker.service 2>/dev/null; then
  echo "mantis-data-worker.service is active"
else
  echo "Starting one-shot data ingest (or start systemd data worker for 24/7)"
  python scripts/update_data_once.py || DATA_RC=$?
  DATA_RC="${DATA_RC:-0}"
fi
python scripts/check_data_worker_health.py || true
python scripts/check_data_freshness.py --require-all-candles || FRESH_RC=$?
FRESH_RC="${FRESH_RC:-0}"

echo ""
echo "==> 3/8 Install eval dependencies if needed"
python -c "import torch, sklearn" 2>/dev/null || pip install -e '.[eval]'

echo ""
echo "==> 4/8 Datalog observe (baseline salience)"
python scripts/run_datalog_replay.py \
  --download \
  --mode observe \
  --hotkey "$HOTKEY" \
  --out artifacts/datalog_replay_report.json || OBSERVE_RC=$?
OBSERVE_RC="${OBSERVE_RC:-0}"

echo ""
echo "==> 5/8 Counterfactual replays (data + alpha)"
python scripts/run_datalog_replay.py \
  --mode counterfactual \
  --model-mode data \
  --overlay-samples 96 \
  --hotkey "$HOTKEY" \
  --out artifacts/datalog_replay_data.json || DATA_CF_RC=$?
DATA_CF_RC="${DATA_CF_RC:-0}"

python scripts/run_datalog_replay.py \
  --mode counterfactual \
  --model-mode alpha \
  --overlay-samples 96 \
  --hotkey "$HOTKEY" \
  --out artifacts/datalog_replay_alpha.json || ALPHA_CF_RC=$?
ALPHA_CF_RC="${ALPHA_CF_RC:-0}"

echo ""
echo "==> 6/8 Research backlog"
python scripts/generate_research_backlog.py --text --out artifacts/research_backlog.json

echo ""
echo "==> 7/8 Local causal backtests (adaptive cache depth)"
python scripts/run_backtest.py --model-mode data --out artifacts/backtests/data_baseline.json || DATA_BT_RC=$?
DATA_BT_RC="${DATA_BT_RC:-0}"
python scripts/run_backtest.py --model-mode alpha --model-name stage9_alpha --out artifacts/backtests/alpha_candidate.json || ALPHA_BT_RC=$?
ALPHA_BT_RC="${ALPHA_BT_RC:-0}"

echo ""
echo "==> 8/8 Competitive readiness score"
python scripts/competitive_readiness_check.py --text --out artifacts/competitive_readiness.json || READINESS_RC=$?
READINESS_RC="${READINESS_RC:-0}"

EXIT=0
for rc in "$PREFLIGHT_RC" "${FRESH_RC:-0}" "$OBSERVE_RC" "$DATA_CF_RC" "$ALPHA_CF_RC" "${DATA_BT_RC:-0}" "${ALPHA_BT_RC:-0}" "${READINESS_RC:-0}"; do
  if [[ "$rc" -ne 0 ]]; then
    EXIT=2
  fi
done

echo ""
if [[ "$EXIT" -eq 0 ]]; then
  echo "Competitiveness checklist complete."
else
  echo "Competitiveness checklist finished with failures (see steps above)."
fi
exit "$EXIT"
