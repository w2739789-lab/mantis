#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sn123_mantis_miner.data.schemas import MS_PER_MINUTE
from sn123_mantis_miner.evaluation.runner import BacktestConfig, run_backtest


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Stage 8 local causal backtest harness.")
    parser.add_argument("--db", default="artifacts/mantis_data.sqlite3")
    parser.add_argument("--out", default="artifacts/backtests/stage8_backtest.json")
    parser.add_argument("--model-name", default="stage6_data_baseline")
    parser.add_argument("--model-version", default="stage8-local")
    parser.add_argument("--model-mode", choices=["data", "alpha"], default="data")
    parser.add_argument("--anchor-symbol", default="BTC")
    parser.add_argument("--max-samples", type=int, default=48)
    parser.add_argument("--stride-bars", type=int, default=10)
    parser.add_argument("--warmup-bars", type=int, default=120)
    parser.add_argument("--interval-ms", type=int, default=MS_PER_MINUTE)
    parser.add_argument("--amplitude", type=float, default=0.12)
    args = parser.parse_args()

    report = run_backtest(
        BacktestConfig(
            cache_path=Path(args.db),
            interval_ms=args.interval_ms,
            anchor_symbol=args.anchor_symbol,
            max_samples=args.max_samples,
            stride_bars=args.stride_bars,
            warmup_bars=args.warmup_bars,
            amplitude=args.amplitude,
            model_name=args.model_name,
            model_version=args.model_version,
            model_mode=args.model_mode,
        )
    )
    report.write_json(args.out)
    summary = {
        "ok": report.payload_valid_rate == 1.0 and len(report.evaluation_times_ms) > 0,
        "out": args.out,
        "evaluation_times": len(report.evaluation_times_ms),
        "payload_valid_rate": report.payload_valid_rate,
        "aggregate_score": report.aggregate_score(),
        "challenge_samples": {r.ticker: r.samples for r in report.challenge_results},
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
