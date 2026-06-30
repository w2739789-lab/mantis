#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sn123_mantis_miner.payload.assemble import build_baseline_embeddings_dict
from sn123_mantis_miner.payload.validate import validate_embeddings


def flatten(value: Any) -> list[float]:
    out: list[float] = []
    def walk(obj: Any) -> None:
        if isinstance(obj, Mapping):
            for key in sorted(obj.keys()):
                walk(obj[key])
        elif isinstance(obj, (list, tuple)):
            for item in obj:
                walk(item)
        else:
            out.append(float(obj))
    walk(value)
    return out


def std(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mu = sum(values) / len(values)
    return (sum((x - mu) ** 2 for x in values) / len(values)) ** 0.5


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Stage 4 baseline signal variance across cycles.")
    parser.add_argument("--start-cycle", type=int, default=1000)
    parser.add_argument("--cycles", type=int, default=24)
    parser.add_argument("--amplitude", type=float, default=0.12)
    parser.add_argument("--min-std", type=float, default=1e-5)
    args = parser.parse_args()

    by_ticker: dict[str, list[float]] = defaultdict(list)
    errors: list[str] = []
    for offset in range(args.cycles):
        payload = build_baseline_embeddings_dict(cycle_id=args.start_cycle + offset, amplitude=args.amplitude)
        result = validate_embeddings(payload)
        if not result.ok:
            errors.extend(result.errors)
        for ticker, value in payload.items():
            by_ticker[ticker].extend(flatten(value))

    rows = []
    for ticker, vals in sorted(by_ticker.items()):
        ticker_std = std(vals)
        rows.append({"ticker": ticker, "scalar_count": len(vals), "std": ticker_std})
        if ticker_std < args.min_std:
            errors.append(f"{ticker}: std {ticker_std:.6g} below min {args.min_std:.6g}")

    print(json.dumps({"ok": not errors, "errors": errors, "summary": rows}, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
