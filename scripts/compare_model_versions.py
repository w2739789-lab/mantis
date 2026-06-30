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

from sn123_mantis_miner.evaluation.registry import compare_reports
from sn123_mantis_miner.evaluation.runner import BacktestReport


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare two Stage 8 backtest report JSON files.")
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    comparison = compare_reports(BacktestReport.from_json(args.candidate), BacktestReport.from_json(args.baseline))
    text = json.dumps(comparison, indent=2, sort_keys=True)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
