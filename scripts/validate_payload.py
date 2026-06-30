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

from sn123_mantis_miner.payload.assemble import build_baseline_embeddings_dict, build_data_driven_embeddings_dict
from sn123_mantis_miner.payload.validate import validate_embeddings
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a ticker-keyed MANTIS embeddings JSON file.")
    parser.add_argument("--input", help="Path to embeddings JSON. If omitted, generates a Stage 6 payload.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--data-driven", action="store_true", help="generate from Stage 6 causal-cache model")
    mode.add_argument("--fallback-baseline", action="store_true", help="generate Stage 4 data-independent baseline")
    parser.add_argument("--db", default=None, help="SQLite causal cache path for --data-driven")
    parser.add_argument("--as-of-ms", type=int, default=None, help="causal as-of timestamp for --data-driven")
    parser.add_argument("--cycle-id", type=int, default=None)
    parser.add_argument("--print-baseline", action="store_true", help="Print generated embeddings.")
    args = parser.parse_args()

    settings = Settings.from_env(load_dotenv_file=False)
    if args.input:
        embeddings = json.loads(Path(args.input).read_text(encoding="utf-8"))
    elif args.fallback_baseline:
        embeddings = build_baseline_embeddings_dict(cycle_id=args.cycle_id, amplitude=settings.baseline_amplitude)
    else:
        embeddings = build_data_driven_embeddings_dict(
            cache_path=args.db or str(settings.data_cache_path),
            as_of_ms=args.as_of_ms,
            cycle_id=args.cycle_id,
            interval_ms=settings.market_candle_interval_ms,
            amplitude=settings.baseline_amplitude,
            market_lookback=settings.data_market_lookback,
            funding_lookback=settings.data_funding_lookback,
        )

    result = validate_embeddings(embeddings)
    if args.print_baseline:
        print(json.dumps(embeddings, indent=2, sort_keys=True))
    print(json.dumps({"ok": result.ok, "errors": result.errors, "warnings": result.warnings}, indent=2))
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
