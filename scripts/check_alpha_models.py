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

from sn123_mantis_miner.models.alpha import ALPHA_TICKERS, build_alpha_embeddings_from_cache_path, summarize_alpha_embeddings
from sn123_mantis_miner.payload.validate import validate_embeddings


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Stage 9 alpha output shapes, bounds, and nonconstant scalar variation.")
    parser.add_argument("--db", default="artifacts/mantis_data.sqlite3")
    parser.add_argument("--as-of-ms", type=int, default=None)
    parser.add_argument("--min-alpha-std", type=float, default=1e-5)
    args = parser.parse_args()

    embeddings, bundle, fallback = build_alpha_embeddings_from_cache_path(args.db, as_of_ms=args.as_of_ms)
    validation = validate_embeddings(embeddings)
    summaries = summarize_alpha_embeddings(embeddings, fallback_tickers=fallback)
    low_variance = [s.ticker for s in summaries if s.ticker in ALPHA_TICKERS and s.std_value < args.min_alpha_std]
    payload = {
        "ok": validation.ok and not low_variance,
        "validation_errors": validation.errors,
        "validation_warnings": validation.warnings,
        "low_variance_alpha_tickers": low_variance,
        "feature_bundle": bundle.to_summary(),
        "fallback_tickers": fallback,
        "summaries": [s.__dict__ for s in summaries],
    }
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
