#!/usr/bin/env bash
# Promote the best locally-measured alpha profile after causal backtests.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ ! -d .venv ]]; then
  echo "ERROR: run ./scripts/setup_linux.sh first." >&2
  exit 1
fi

# shellcheck disable=SC1091
source .venv/bin/activate

mkdir -p artifacts/backtests

DATA_OUT="artifacts/backtests/data_baseline.json"
ALPHA_OUT="artifacts/backtests/alpha_candidate.json"
GATE_OUT="artifacts/alpha_deployment_gate.json"
READINESS_OUT="artifacts/competitive_readiness.json"

echo "==> 1/4 Data baseline backtest"
python scripts/run_backtest.py --model-mode data --out "$DATA_OUT"

echo ""
echo "==> 2/4 Alpha candidate backtest"
python scripts/run_backtest.py --model-mode alpha --model-name stage9_alpha --out "$ALPHA_OUT"

echo ""
echo "==> 3/4 Lane promotion gate"
python scripts/write_lane_alpha_gate.py \
  --baseline "$DATA_OUT" \
  --candidate "$ALPHA_OUT" \
  --out "$GATE_OUT" || GATE_RC=$?
GATE_RC="${GATE_RC:-0}"

echo ""
echo "==> 4/4 Competitive readiness score"
python scripts/competitive_readiness_check.py \
  --data-backtest "$DATA_OUT" \
  --alpha-backtest "$ALPHA_OUT" \
  --out "$READINESS_OUT" \
  --text || READINESS_RC=$?
READINESS_RC="${READINESS_RC:-0}"

if [[ "$GATE_RC" -eq 0 ]]; then
  echo ""
  echo "Alpha gate written to $GATE_OUT"
  echo "Set MANTIS_USE_ALPHA_MODELS=true and MANTIS_ALPHA_REQUIRE_GATE=true after VPS datalog replay confirms uplift."
else
  echo ""
  echo "Alpha gate not approved; keep MANTIS_USE_ALPHA_MODELS=false until counterfactual replay shows uplift."
fi

exit "$READINESS_RC"
