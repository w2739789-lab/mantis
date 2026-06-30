#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sn123_mantis_miner.data.feed_worker import DataFeedConfig, DataFeedWorker
from sn123_mantis_miner.data.binance import BinancePublicClient
from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.symbols import ExchangeSymbolMapper, mantis_crypto_assets, mantis_funding_assets, select_assets
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one Stage 7 live-data cache update.")
    parser.add_argument("--db", type=Path, help="SQLite cache path")
    parser.add_argument("--assets", default=None, help="comma-separated candle assets or auto")
    parser.add_argument("--funding-assets", default=None, help="comma-separated funding assets or auto")
    parser.add_argument("--no-candles", action="store_true")
    parser.add_argument("--no-funding", action="store_true")
    parser.add_argument("--lookback-minutes", type=int)
    parser.add_argument("--funding-lookback-hours", type=int)
    parser.add_argument("--max-pages", type=int)
    args = parser.parse_args()

    settings = Settings.from_env()
    if args.db:
        settings = replace(settings, data_cache_path=args.db)
    cfg = DataFeedConfig.from_settings(settings)
    if args.assets is not None:
        cfg = replace(cfg, candle_assets=tuple(select_assets(args.assets, default=mantis_crypto_assets())))
    if args.funding_assets is not None:
        cfg = replace(cfg, funding_assets=tuple(select_assets(args.funding_assets, default=mantis_funding_assets())))
    if args.lookback_minutes is not None:
        cfg = replace(cfg, lookback_minutes=args.lookback_minutes)
    if args.funding_lookback_hours is not None:
        cfg = replace(cfg, funding_lookback_hours=args.funding_lookback_hours)
    if args.max_pages is not None:
        cfg = replace(cfg, max_pages=args.max_pages)

    with CausalDataCache(settings.data_cache_path) as cache:
        worker = DataFeedWorker(
            cache=cache,
            client=BinancePublicClient.from_settings(settings),
            mapper=ExchangeSymbolMapper.from_env(),
            config=cfg,
        )
        report = worker.update_once(fetch_candles=not args.no_candles, fetch_funding=not args.no_funding)
    print(json.dumps(report.to_dict(), indent=2, default=str))
    return 0 if report.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
