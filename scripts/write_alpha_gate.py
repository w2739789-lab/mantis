#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sn123_mantis_miner.evaluation.promotion import PromotionRules, evaluate_promotion
from sn123_mantis_miner.evaluation.runner import BacktestReport


def main() -> int:
    parser = argparse.ArgumentParser(description="Write an alpha deployment gate file after comparing candidate and baseline reports.")
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--out", default="artifacts/alpha_deployment_gate.json")
    parser.add_argument("--min-aggregate-delta", type=float, default=-0.005)
    parser.add_argument("--max-regressed", type=int, default=4)
    parser.add_argument("--min-eval-times", type=int, default=8)
    parser.add_argument("--min-samples", type=int, default=4)
    parser.add_argument("--min-auc", type=float, default=0.45)
    parser.add_argument("--min-multiclass-accuracy", type=float, default=0.18)
    args = parser.parse_args()

    candidate = BacktestReport.from_json(args.candidate)
    baseline = BacktestReport.from_json(args.baseline)
    decision = evaluate_promotion(
        candidate,
        baseline=baseline,
        rules=PromotionRules(
            min_total_eval_times=args.min_eval_times,
            min_samples_per_challenge=args.min_samples,
            min_aggregate_delta=args.min_aggregate_delta,
            max_regressed_challenges=args.max_regressed,
            min_auc_for_binary=args.min_auc,
            min_accuracy_for_multiclass=args.min_multiclass_accuracy,
        ),
    )
    payload = {
        "ok": decision.ok,
        "approved": decision.ok,
        "promoted": decision.ok,
        "created_at_ms": int(time.time() * 1000),
        "candidate": args.candidate,
        "baseline": args.baseline,
        "decision": decision.to_dict(),
    }
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if decision.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
