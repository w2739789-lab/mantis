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

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE
from sn123_mantis_miner.research.diagnostics import diagnose_features, diagnose_signals


def _parse_times(raw: str | None, as_of_ms: int, count: int, stride_ms: int) -> list[int]:
    if raw:
        return [int(part.strip()) for part in raw.split(",") if part.strip()]
    return [as_of_ms - (count - idx - 1) * stride_ms for idx in range(count)]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Stage 10 feature and signal diagnostics.")
    parser.add_argument("--db", default="artifacts/mantis_data.sqlite3")
    parser.add_argument("--as-of-ms", type=int, default=None)
    parser.add_argument("--interval-ms", type=int, default=MS_PER_MINUTE)
    parser.add_argument("--model-mode", choices=["data", "alpha"], default="alpha")
    parser.add_argument("--times", default=None, help="Comma-separated as-of ms values for signal diagnostics")
    parser.add_argument("--signal-count", type=int, default=8)
    parser.add_argument("--signal-stride-bars", type=int, default=5)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    as_of_ms = args.as_of_ms or int(time.time() * 1000)
    times = _parse_times(args.times, as_of_ms, args.signal_count, args.signal_stride_bars * args.interval_ms)
    with CausalDataCache(args.db) as cache:
        feature_report = diagnose_features(cache, as_of_ms=as_of_ms, interval_ms=args.interval_ms)
        signal_report = diagnose_signals(cache, evaluation_times_ms=times, model_mode=args.model_mode, interval_ms=args.interval_ms)
    payload = {"features": feature_report.to_dict(), "signals": signal_report.to_dict()}
    text = json.dumps(payload, indent=2, sort_keys=True)
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(text)
    return 0 if feature_report.ok and signal_report.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
