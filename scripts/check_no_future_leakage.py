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

from sn123_mantis_miner.data.aligner import CausalDataAligner
from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.quality import assess_snapshot
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE, MS_PER_HOUR
from sn123_mantis_miner.mantis_public import config


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a causally safe snapshot and verify no future data is used.")
    parser.add_argument("--db", default="artifacts/mantis_data.sqlite3")
    parser.add_argument("--as-of-ms", type=int, required=True)
    parser.add_argument("--interval-ms", type=int, default=MS_PER_MINUTE)
    parser.add_argument("--symbols", nargs="*", default=config.TRADE_MIX_ASSETS)
    args = parser.parse_args()

    funding_symbols = [s for s in args.symbols if s in config.FUNDING_ASSETS]
    with CausalDataCache(args.db) as cache:
        aligner = CausalDataAligner(cache)
        snapshot = aligner.snapshot(
            as_of_ms=args.as_of_ms,
            candle_symbols=args.symbols,
            interval_ms=args.interval_ms,
            funding_symbols=funding_symbols,
        )
        report = assess_snapshot(
            snapshot,
            max_candle_age_ms=3 * args.interval_ms,
            max_funding_age_ms=24 * MS_PER_HOUR,
            require_all_candles=True,
            require_all_funding=False,
        )
        payload = {
            "ok": report.ok and not snapshot.has_future_leakage,
            "as_of_ms": args.as_of_ms,
            "max_source_time_ms": snapshot.max_source_time_ms,
            "missing_candles": snapshot.missing_candles,
            "missing_funding": snapshot.missing_funding,
            "quality": report.as_dict(),
        }
    print(json.dumps(payload, indent=2))
    return 0 if payload["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
