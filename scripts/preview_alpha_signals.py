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

from sn123_mantis_miner.payload.assemble import build_alpha_signal_report
from sn123_mantis_miner.payload.validate import validate_embeddings
from sn123_mantis_miner.models.alpha import build_alpha_embeddings_from_cache_path
from sn123_mantis_miner.ops.alpha_gate import parse_enabled_alpha_lanes


def main() -> int:
    parser = argparse.ArgumentParser(description="Preview Stage 9 high-priority alpha signals from the causal cache.")
    parser.add_argument("--db", default="artifacts/mantis_data.sqlite3")
    parser.add_argument("--out", default=None)
    parser.add_argument("--as-of-ms", type=int, default=None)
    parser.add_argument("--cycle-id", type=int, default=None)
    parser.add_argument("--interval-ms", type=int, default=60_000)
    parser.add_argument("--market-lookback", type=int, default=240)
    parser.add_argument("--funding-lookback", type=int, default=48)
    parser.add_argument("--enabled-lanes", default="auto", help="Comma-separated Stage 10 alpha lanes/tickers")
    args = parser.parse_args()
    enabled_tickers = parse_enabled_alpha_lanes(args.enabled_lanes)

    embeddings, bundle, fallback = build_alpha_embeddings_from_cache_path(
        args.db,
        as_of_ms=args.as_of_ms,
        cycle_id=args.cycle_id,
        interval_ms=args.interval_ms,
        market_lookback=args.market_lookback,
        funding_lookback=args.funding_lookback,
        enabled_tickers=enabled_tickers,
    )
    validation = validate_embeddings(embeddings)
    report = build_alpha_signal_report(
        cache_path=args.db,
        as_of_ms=args.as_of_ms,
        cycle_id=args.cycle_id,
        interval_ms=args.interval_ms,
        market_lookback=args.market_lookback,
        funding_lookback=args.funding_lookback,
        enabled_tickers=enabled_tickers,
    )
    payload = {
        "ok": validation.ok,
        "errors": validation.errors,
        "warnings": validation.warnings,
        "feature_bundle": bundle.to_summary(),
        "enabled_tickers": list(enabled_tickers),
        "fallback_tickers": fallback,
        "report": report,
        "embeddings": embeddings,
    }
    text = json.dumps(payload, indent=2, sort_keys=True)
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(text)
    return 0 if validation.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
