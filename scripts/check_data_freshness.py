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

from sn123_mantis_miner.data.binance import interval_to_ms
from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.freshness import check_cache_freshness
from sn123_mantis_miner.data.symbols import mantis_crypto_assets, mantis_funding_assets, select_assets
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Stage 7 cache freshness and no-future-leakage status.")
    parser.add_argument("--db", type=Path, help="SQLite cache path")
    parser.add_argument("--as-of-ms", type=int, default=None)
    parser.add_argument("--assets", default="auto")
    parser.add_argument("--funding-assets", default="auto")
    parser.add_argument("--require-all-candles", action="store_true")
    parser.add_argument("--require-all-funding", action="store_true")
    args = parser.parse_args()

    settings = Settings.from_env()
    path = args.db or settings.data_cache_path
    as_of_ms = args.as_of_ms if args.as_of_ms is not None else int(time.time() * 1000)
    candle_symbols = select_assets(args.assets, default=mantis_crypto_assets())
    funding_symbols = select_assets(args.funding_assets, default=mantis_funding_assets())
    interval_ms = interval_to_ms(settings.data_feed_candle_interval)

    with CausalDataCache(path) as cache:
        status = check_cache_freshness(
            cache,
            as_of_ms=as_of_ms,
            candle_symbols=candle_symbols,
            funding_symbols=funding_symbols,
            interval_ms=interval_ms,
            max_candle_age_ms=settings.max_candle_age_ms,
            max_funding_age_ms=settings.max_funding_age_ms,
            require_all_candles=args.require_all_candles,
            require_all_funding=args.require_all_funding,
        )
    print(json.dumps(status.__dict__, indent=2, default=str))
    return 0 if status.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
