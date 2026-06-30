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

from sn123_mantis_miner.payload.assemble import build_data_driven_signal_report
from sn123_mantis_miner.payload.validate import validate_embeddings
from sn123_mantis_miner.models.data_engine import build_data_driven_embeddings_from_cache_path
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Preview Stage 6 causal-cache data-driven baseline signals.")
    parser.add_argument("--db", default=None, help="SQLite causal cache path")
    parser.add_argument("--as-of-ms", type=int, default=None)
    parser.add_argument("--cycle-id", type=int, default=None)
    parser.add_argument("--amplitude", type=float, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    settings = Settings.from_env(load_dotenv_file=False)
    amplitude = settings.baseline_amplitude if args.amplitude is None else args.amplitude
    db = args.db or str(settings.data_cache_path)
    embeddings, bundle, fallback_tickers = build_data_driven_embeddings_from_cache_path(
        db,
        as_of_ms=args.as_of_ms,
        cycle_id=args.cycle_id,
        interval_ms=settings.market_candle_interval_ms,
        amplitude=amplitude,
        market_lookback=settings.data_market_lookback,
        funding_lookback=settings.data_funding_lookback,
    )
    validation = validate_embeddings(embeddings)
    report = build_data_driven_signal_report(
        cache_path=db,
        as_of_ms=args.as_of_ms,
        cycle_id=args.cycle_id,
        interval_ms=settings.market_candle_interval_ms,
        amplitude=amplitude,
        market_lookback=settings.data_market_lookback,
        funding_lookback=settings.data_funding_lookback,
    )
    payload = {
        "ok": validation.ok,
        "errors": validation.errors,
        "warnings": validation.warnings,
        "feature_bundle": bundle.to_summary(),
        "fallback_tickers": fallback_tickers,
        "report": report,
        "embeddings": embeddings,
    }
    text = json.dumps(payload, indent=2, sort_keys=True)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
        print(json.dumps({"ok": validation.ok, "out": str(args.out), "fallback_tickers": fallback_tickers}, indent=2))
    else:
        print(text)
    return 0 if validation.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
