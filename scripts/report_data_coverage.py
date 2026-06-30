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

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.coverage import build_data_coverage_report
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE


def main() -> int:
    parser = argparse.ArgumentParser(description="Report live-data coverage/staleness for MANTIS alpha deployment.")
    parser.add_argument("--db", default="artifacts/mantis_data.sqlite3")
    parser.add_argument("--as-of-ms", type=int, default=None)
    parser.add_argument("--interval-ms", type=int, default=MS_PER_MINUTE)
    parser.add_argument("--max-candle-age-ms", type=int, default=180_000)
    parser.add_argument("--max-funding-age-ms", type=int, default=86_400_000)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    as_of_ms = args.as_of_ms or int(time.time() * 1000)
    with CausalDataCache(args.db) as cache:
        report = build_data_coverage_report(
            cache,
            as_of_ms=as_of_ms,
            interval_ms=args.interval_ms,
            max_candle_age_ms=args.max_candle_age_ms,
            max_funding_age_ms=args.max_funding_age_ms,
        )
    payload = report.to_dict()
    text = json.dumps(payload, indent=2, sort_keys=True)
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(text)
    return 0 if report.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
