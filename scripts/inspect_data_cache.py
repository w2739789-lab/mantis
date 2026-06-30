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


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect Stage 5/6 SQLite data cache counts and symbols.")
    parser.add_argument("--db", default="artifacts/mantis_data.sqlite3")
    args = parser.parse_args()

    with CausalDataCache(args.db) as cache:
        report = {
            "db": args.db,
            "row_counts": cache.row_counts(),
            "candle_symbols": cache.candle_symbols(),
            "funding_symbols": cache.funding_symbols(),
        }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
