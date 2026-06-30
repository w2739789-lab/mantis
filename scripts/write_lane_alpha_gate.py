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

from sn123_mantis_miner.evaluation.lane_promotion import LanePromotionRules, evaluate_lane_promotions
from sn123_mantis_miner.evaluation.runner import BacktestReport


def main() -> int:
    parser = argparse.ArgumentParser(description="Write a Stage 10 lane-scoped alpha deployment gate.")
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--out", default="artifacts/alpha_deployment_gate.json")
    parser.add_argument("--lanes", default="auto")
    parser.add_argument("--min-samples", type=int, default=4)
    parser.add_argument("--min-lane-delta", type=float, default=-0.005)
    parser.add_argument("--min-ticker-delta", type=float, default=-0.020)
    parser.add_argument("--max-fallback-tickers", type=int, default=0)
    args = parser.parse_args()
    lanes = None if args.lanes.lower() == "auto" else [x.strip() for x in args.lanes.split(",") if x.strip()]
    candidate = BacktestReport.from_json(args.candidate)
    baseline = BacktestReport.from_json(args.baseline)
    report = evaluate_lane_promotions(
        candidate,
        baseline=baseline,
        lanes=lanes,
        rules=LanePromotionRules(
            min_samples_per_ticker=args.min_samples,
            min_lane_delta=args.min_lane_delta,
            min_ticker_delta=args.min_ticker_delta,
            max_fallback_tickers_per_lane=args.max_fallback_tickers,
        ),
    )
    report.write_json(args.out)
    print(json.dumps(report.to_dict(), indent=2, sort_keys=True))
    return 0 if report.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
