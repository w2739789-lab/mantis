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

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.market_data import CsvCandleSource


def main() -> int:
    parser = argparse.ArgumentParser(description="Import OHLCV candles from CSV into Stage 5/6 cache.")
    parser.add_argument("csv_path")
    parser.add_argument("--db", default="artifacts/mantis_data.sqlite3")
    parser.add_argument("--symbols", nargs="*")
    args = parser.parse_args()

    source = CsvCandleSource(args.csv_path)
    candles = source.load_candles(symbols=args.symbols)
    with CausalDataCache(args.db) as cache:
        inserted = cache.upsert_candles(candles)
        counts = cache.row_counts()
    print(json.dumps({"inserted_candles": inserted, "row_counts": counts}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
