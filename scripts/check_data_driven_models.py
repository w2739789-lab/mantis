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

from sn123_mantis_miner.models.data_engine import build_data_driven_embeddings_from_cache_path
from sn123_mantis_miner.payload.validate import validate_embeddings
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Stage 6 data-driven model output and causal feature coverage.")
    parser.add_argument("--db", default=None)
    parser.add_argument("--as-of-ms", type=int, default=None)
    parser.add_argument("--allow-fallback", action="store_true", help="do not fail if some/all tickers use fallback")
    args = parser.parse_args()

    settings = Settings.from_env(load_dotenv_file=False)
    db = args.db or str(settings.data_cache_path)
    embeddings, bundle, fallback_tickers = build_data_driven_embeddings_from_cache_path(
        db,
        as_of_ms=args.as_of_ms,
        interval_ms=settings.market_candle_interval_ms,
        amplitude=settings.baseline_amplitude,
        market_lookback=settings.data_market_lookback,
        funding_lookback=settings.data_funding_lookback,
    )
    validation = validate_embeddings(embeddings)
    errors = list(validation.errors)
    bundle.require_no_future_leakage()
    if fallback_tickers and not args.allow_fallback:
        errors.append(f"fallback tickers present: {fallback_tickers}")
    result = {
        "ok": not errors,
        "errors": errors,
        "warnings": validation.warnings,
        "fallback_tickers": fallback_tickers,
        "feature_bundle": bundle.to_summary(),
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
